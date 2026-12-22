"""Pruebas de integración en un servidor MySQL temporal sin datos de la instalación."""

import os
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from queue import LifoQueue

import pymysql
import pytest


def mysql_tool(name):
    tool = shutil.which(name) or f"C:/Program Files/MySQL/MySQL Server 8.0/bin/{name}.exe"
    if not Path(tool).is_file():
        message = f"Se necesita {name} de MySQL 8 para las pruebas aisladas"
        if os.getenv("CI"):
            pytest.fail(message)
        pytest.skip(message)
    return tool


@pytest.fixture(scope="session")
def mysql_server(tmp_path_factory):
    exe = mysql_tool("mysqld")
    folder = tmp_path_factory.mktemp("omr_mysql")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = [
        exe,
        "--no-defaults",
        f"--datadir={folder}/db",
        "--mysqlx=OFF",
        "--lower-case-table-names=1",
        "--bind-address=127.0.0.1",
        f"--port={port}",
        "--innodb-buffer-pool-size=64M",
        f"--log-error={folder}/server.log",
    ]
    if os.name != "nt":
        args.extend([f"--socket={folder}/mysql.sock", f"--pid-file={folder}/server.pid",
                     f"--secure-file-priv={folder}"])
    password = secrets.token_hex(24)
    client_password = secrets.token_hex(24)
    init = folder / "init.sql"
    init.write_text(
        f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n"
        f"CREATE USER 'lectoromr_app'@'localhost' IDENTIFIED BY '{client_password}';\n",
        encoding="ascii",
    )
    subprocess.run([*args, "--initialize-insecure"], check=True)
    proc = subprocess.Popen(
        [*args, "--init-file=" + str(init)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    try:
        for _ in range(100):
            if proc.poll() is not None:
                pytest.fail("MySQL temporal no inició")
            try:
                conn = pymysql.connect(
                    host="127.0.0.1", port=port, user="root", password=password, autocommit=True
                )
                break
            except pymysql.MySQLError:
                time.sleep(0.25)
        else:
            pytest.fail("MySQL temporal no responde")
        init.unlink()
        config = folder / "client.cnf"
        config.write_text(
            f"[client]\nhost=127.0.0.1\nprotocol=tcp\nport={port}\nuser=root\npassword={password}\n",
            encoding="ascii",
        )
        try:
            yield conn, port, client_password, config
        finally:
            config.unlink()
    finally:
        if proc.poll() is None:
            if "conn" in locals() and conn.open:
                conn.cursor().execute("SHUTDOWN")
            else:
                proc.terminate()
            proc.wait(timeout=30)


@pytest.fixture
def mysql_db(mysql_server, monkeypatch):
    from app import auth

    conn, port, password, _ = mysql_server
    name = "test_" + secrets.token_hex(6)
    with conn.cursor() as cur:
        for file in ["EsquemaLectorOMR", "FlujoOMR", "AreasAdmision", "PermisosFlujoOMR"]:
            sql = (
                Path("database", file + ".sql").read_text(encoding="utf-8-sig").replace("LectorOMRDemo", name)
            )
            for statement in sql.split(";"):
                if statement.strip():
                    cur.execute(statement)
        cur.execute(
            "INSERT INTO Usuario(Dni,NombreCompleto,ContrasenaHash,Rol) VALUES "
            "('00000000','Admin','test','Administrador'),('12345678','Docente','test','Docente')"
        )
        cur.execute("INSERT INTO Alumno(Codigo,Dni,NombreCompleto,Carrera) VALUES "
                    "('80000001','80000001','Uno','Agronomía'),('80000002','80000002','Dos',NULL)")
    connect = pymysql.connect

    def isolated(**kw):
        kw.update(host="127.0.0.1", port=port, user="lectoromr_app", password=password, database=name)
        return connect(**kw)

    monkeypatch.setenv("OMR_DB_PASSWORD", password)
    monkeypatch.setattr(pymysql, "connect", isolated)
    pool = LifoQueue(maxsize=8)
    monkeypatch.setattr(auth, "_idle_connections", pool)
    yield name
    while not pool.empty():
        pool.get_nowait().close()


@pytest.fixture
def setup(mysql_db):
    from fastapi.testclient import TestClient

    from app import auth, main

    user = dict(id=1, name="Administración", role="Administrador")
    main.app.dependency_overrides[auth.current_user] = lambda: user
    try:
        with TestClient(main.app) as client:
            yield client, user
    finally:
        main.app.dependency_overrides.clear()
