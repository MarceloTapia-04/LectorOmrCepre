"""Reinicio real de Uvicorn y recuperación en otra base del servidor temporal."""

import multiprocessing
import os
import secrets
import socket
import subprocess
import threading
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import httpx
import uvicorn
from conftest import mysql_tool
from test_workflow import configure

from app import auth


def serve_test_app(sock, port, password, database, stop):
    os.environ.update(OMR_DB_PORT=str(port), OMR_DB_NAME=database,
                      OMR_DB_USER="lectoromr_app", OMR_DB_PASSWORD=password)
    server = uvicorn.Server(uvicorn.Config("app.main:app", log_level="error"))

    def shutdown():
        stop.wait()
        server.should_exit = True

    threading.Thread(target=shutdown, daemon=True).start()
    server.run(sockets=[sock])


@contextmanager
def live_app(mysql_server, database):
    _, port, password, _ = mysql_server
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        process = context.Process(target=serve_test_app, args=(sock, port, password, database, stop))
        process.start()
        try:
            with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
                for _ in range(200):
                    try:
                        if client.get("/").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    assert process.is_alive()
                    stop.wait(0.1)
                else:
                    raise TimeoutError("Uvicorn no inició")
                yield client
        finally:
            stop.set()
            process.join(timeout=15)
            if process.is_alive():
                process.terminate()
                process.join()
            assert process.exitcode == 0


def restore_copy(mysql_server, source):
    root, _, _, config = mysql_server
    target = "restore_" + secrets.token_hex(6)
    defaults = f"--defaults-file={config}"
    sql = subprocess.check_output(
        [
            mysql_tool("mysqldump"),
            defaults,
            "--hex-blob",
            "--single-transaction",
            "--set-gtid-purged=OFF",
            "--no-tablespaces",
            source,
        ]
    )
    with root.cursor() as cur:
        cur.execute(f"CREATE DATABASE {target} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    # Algunas versiones de mysqldump califican las vistas con el nombre de la base original.
    sql = sql.replace(f"`{source}`.".encode(), f"`{target}`.".encode())
    subprocess.run([mysql_tool("mysql"), defaults, target], input=sql, check=True)
    grants = Path("database/PermisosFlujoOMR.sql").read_text(encoding="utf-8-sig")
    with root.cursor() as cur:
        for statement in grants.replace("LectorOMRDemo", target).split(";"):
            if statement.strip():
                cur.execute(statement)
    return target


def test_restart_and_restore(setup, mysql_server, mysql_db):
    client, _ = setup
    eid = configure(client)
    password = secrets.token_hex(16)
    with mysql_server[0].cursor() as cur:
        cur.execute("UPDATE Usuario SET ContrasenaHash=%s WHERE UsuarioId=2", (auth.password_hash(password),))
    credentials = dict(dni="12345678", password=password)
    with live_app(mysql_server, mysql_db) as teacher:
        assert teacher.post("/api/login", json=credentials).is_success
        pdf = Path("documentacion/demostracion/Ficha-demo.pdf").read_bytes()
        batch = teacher.post(
            "/api/batches", files={"files": ("demo.pdf", pdf)}, data=dict(exam_type="T01", evaluation=eid)
        ).json()
        sid = batch["sheets"][0]["id"]
        path = "/api/sheets/" + sid
        assert teacher.post(path + "/student", json=dict(student_id=1, revision=1)).is_success
        assert teacher.post(path + "/approve", json=dict(confirmed=True, revision=2)).is_success
        expected_answers = teacher.get(path).json()["answers"]
        expected_history = teacher.get("/api/history/" + sid).json()
        assert len(expected_answers) == 140 and len(expected_history) == 3
    with mysql_server[0].cursor() as cur:
        cur.execute(
            "SELECT SHA2(ImagenOriginal,256), SHA2(ImagenCorregida,256) FROM ImagenHoja WHERE HojaId=%s",
            (sid,),
        )
        hashes = cur.fetchone()
    for restore in (False, True):
        database = restore_copy(mysql_server, mysql_db) if restore else mysql_db
        with live_app(mysql_server, database) as teacher:
            assert teacher.get(path).status_code == 401
            assert teacher.post("/api/login", json=credentials).is_success
            saved = teacher.get("/api/batches/" + batch["id"]).json()
            assert saved["version"] == batch["version"] == 1
            assert saved["key"] == batch["key"]
            recovered = saved["sheets"]
            assert len(recovered) == 1 and recovered[0]["id"] == sid
            assert recovered[0]["status"] == "approved" and recovered[0]["score"] == 99.7
            assert teacher.get(path).json()["answers"] == expected_answers
            assert teacher.get("/api/history/" + sid).json() == expected_history
            with mysql_server[0].cursor() as cur:
                cur.execute(f"SELECT COUNT(*) FROM {database}.RespuestaHoja WHERE HojaId=%s", (sid,))
                assert cur.fetchone()[0] == 140
                cur.execute(f"SELECT Nota,VersionClave FROM {database}.ResultadoEvaluacion WHERE HojaId=%s", (sid,))
                score, version = cur.fetchone()
                assert float(score) == 99.7 and version == 1
            for suffix, expected in zip(("/source-image", "/image"), hashes, strict=True):
                image = teacher.get(path + suffix)
                assert image.is_success and sha256(image.content).hexdigest() == expected
