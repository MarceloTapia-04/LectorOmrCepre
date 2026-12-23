import hashlib
import hmac
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Full, LifoQueue
from threading import Lock

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

router = APIRouter(prefix="/api")
COOKIE = "omr_session"
TTL = 8 * 3600
sessions: dict[str, tuple[int, float]] = {}
session_lock = Lock()
_idle_connections = LifoQueue(maxsize=8)


class Credentials(BaseModel):
    dni: str = Field(pattern=r"^(admin|[0-9]{8})$")
    password: SecretStr = Field(min_length=1, max_length=256)


def _acquire_connection():
    # Una conexión prestada queda fuera de la cola hasta terminar la petición.
    while True:
        try:
            connection = _idle_connections.get_nowait()
        except Empty:
            break
        try:
            connection.ping(reconnect=False)
            return connection
        except (OSError, pymysql.MySQLError):
            if connection.open:
                connection.close()

    password = os.getenv("OMR_DB_PASSWORD")
    if not password:
        directory = Path(os.getenv("LOCALAPPDATA", Path.home())) / "LectorOMR"
        password = (directory / "mysql.password").read_text(encoding="utf-8").strip()
    return pymysql.connect(
        host="127.0.0.1", user=os.getenv("OMR_DB_USER", "lectoromr_app"),
        port=int(os.getenv("OMR_DB_PORT", "3306")), database=os.getenv("OMR_DB_NAME", "LectorOMRDemo"),
        password=password, charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor, connect_timeout=4, read_timeout=30, binary_prefix=True,
        init_command="SET time_zone = '+00:00'",
    )


@contextmanager
def database():
    connection = None
    try:
        connection = _acquire_connection()
        yield connection
        # Las escrituras válidas ya hicieron commit. Descartar cambios pendientes
        # y finalizar también las transacciones de solo lectura antes de reutilizar.
        connection.rollback()
        try:
            _idle_connections.put_nowait(connection)
            connection = None
        except Full:
            pass
    except (OSError, pymysql.MySQLError) as exc:
        raise HTTPException(503, "No se pudo consultar MySQL. Revise la conexión de Lector OMR.") from exc
    finally:
        if connection is not None and connection.open:
            connection.close()


def lookup_user(*, dni=None, user_id=None):
    with database() as connection, connection.cursor() as cursor:
        query = "SELECT UsuarioId AS id, NombreCompleto AS name, Rol AS role"
        if dni is not None:
            cursor.execute(query + ", ContrasenaHash FROM Usuario WHERE Activo=1 AND Dni=%s", (dni,))
        else:
            cursor.execute(query + " FROM Usuario WHERE Activo=1 AND UsuarioId=%s", (user_id,))
        return cursor.fetchone()


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def revoke_sessions(user_id: int):
    with session_lock:
        for token, (owner, _) in list(sessions.items()):
            if owner == user_id:
                del sessions[token]


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or rounds != "600000":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(digest, bytes.fromhex(expected))
    except ValueError:
        return False


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    # El esquema exige un DNI numérico. El identificador reservado solo admite el alias admin.
    admin_login = credentials.dni == "admin"
    user = lookup_user(dni="00000000" if admin_login else credentials.dni)
    if (not user or credentials.dni == "00000000"
            or (admin_login and user["role"] != "Administrador")
            or not verify_password(credentials.password.get_secret_value(), user.pop("ContrasenaHash"))):
        raise HTTPException(401, "Usuario o contraseña incorrectos.")
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    with session_lock:
        sessions.pop(request.cookies.get(COOKIE), None)
        for key, (_, expiry) in list(sessions.items()):
            if expiry <= now:
                del sessions[key]
        sessions[token] = (user["id"], now + TTL)
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    return user


@router.post("/logout")
def logout(request: Request, response: Response):
    with session_lock:
        sessions.pop(request.cookies.get(COOKIE), None)
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/session")
def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    with session_lock:
        session = sessions.get(token)
    if session and session[1] > time.monotonic():
        user = lookup_user(user_id=session[0])
        if user:
            return user
    with session_lock:
        sessions.pop(token, None)
    raise HTTPException(401, "Inicie sesión para continuar.")


def administrator(user=Depends(current_user)):
    if user["role"] != "Administrador":
        raise HTTPException(403, "Esta acción requiere permisos de administrador.")
