"""Las operaciones consecutivas comparten conexiones, pero no transacciones."""

import pytest

from app import auth


def test_reuse_isolation_and_disconnect(mysql_db):
    with auth.database() as original, original.cursor() as cur:
        cur.execute("UPDATE Alumno SET NombreCompleto='Sin confirmar' WHERE AlumnoId=1")
    with auth.database() as reused, reused.cursor() as cur:
        assert reused is original
        cur.execute("SELECT NombreCompleto FROM Alumno WHERE AlumnoId=1")
        assert cur.fetchone()["NombreCompleto"] == "Uno"
        with auth.database() as concurrent:
            assert concurrent is not reused

    # Simula el cierre de la conexión inactiva por el servidor.
    original.close()
    with auth.database() as replacement, replacement.cursor() as cur:
        assert replacement is not original
        cur.execute("SELECT DATABASE() AS db")
        assert cur.fetchone()["db"] == mysql_db


def test_failed_write_is_not_replayed(mysql_db):
    with pytest.raises(ValueError):
        with auth.database() as failed, failed.cursor() as cur:
            cur.execute("UPDATE Alumno SET NombreCompleto='Descartar' WHERE AlumnoId=1")
            raise ValueError("Cancelar transacción")
    assert not failed.open
    with auth.database() as connection, connection.cursor() as cur:
        cur.execute("SELECT NombreCompleto FROM Alumno WHERE AlumnoId=1")
        assert cur.fetchone()["NombreCompleto"] == "Uno"
