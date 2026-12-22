"""Medición opcional del flujo HTTP completo en MySQL temporal."""

from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

import pymupdf
import pytest
from fastapi import HTTPException
from test_workflow import TEACHER

from app import auth


@pytest.fixture
def database_diagnostics(monkeypatch):
    """Conserva el diagnóstico del servidor temporal si la API devuelve un error de base de datos."""
    database = auth.database

    @contextmanager
    def diagnostic_connection():
        try:
            with database() as connection:
                yield connection
        except HTTPException as error:
            if error.status_code == 503 and error.__cause__ is not None:
                raise RuntimeError("Fallo de MySQL en la prueba de carga") from error.__cause__
            raise

    monkeypatch.setattr(auth, "database", diagnostic_connection)


@pytest.mark.usefixtures("database_diagnostics")
@pytest.mark.parametrize("size", [100, 500, 2000])
def test_batch_performance(setup, mysql_server, size):
    client, user = setup
    with mysql_server[0].cursor() as cur:
        cur.executemany(
            "INSERT INTO Alumno(Codigo,Dni,NombreCompleto,Carrera) VALUES (%s,%s,%s,'Agronomía')",
            [(str(90000000 + i), str(90000000 + i), f"Prueba {i}") for i in range(size)],
        )
        cur.execute("SELECT AlumnoId FROM Alumno WHERE Dni LIKE '9%' ORDER BY AlumnoId")
        students = [row[0] for row in cur.fetchall()]
    url = "/api/admin/evaluations"
    eid = client.post(url, json={"title": "Carga", "exam_date": "2027-01-06"}).json()["id"]
    url += "/" + eid
    assert client.post(url + "/assignments", json=dict(students=students, teacher=2)).is_success
    assert client.post(url + "/keys", json=dict(kind="T01", answers="A" * 140)).is_success
    user.update(TEACHER)
    # El PDF se renderiza a 2x. Medimos a la resolución nativa del lector.
    with pymupdf.open(Path("documentacion/demostracion/Ficha-demo.pdf")) as source, pymupdf.open() as pdf:
        for _ in range(size):
            page = pdf.new_page(width=640, height=460)
            page.show_pdf_page(page.rect, source, 0, keep_proportion=False)
        content = pdf.tobytes()

    start = perf_counter()
    response = client.post(
        "/api/batches", files={"files": ("carga.pdf", content)}, data=dict(exam_type="T01", evaluation=eid)
    )
    assert response.is_success, response.text[:300]
    batch = response.json()
    reading = perf_counter() - start
    print(f"{size} hojas, lectura {reading:.2f} s", flush=True)
    assert len(batch["sheets"]) == size
    start = perf_counter()
    for index, (sheet, student) in enumerate(zip(batch["sheets"], students, strict=True), 1):
        path = "/api/sheets/" + sheet["id"]
        read = client.get(path)
        assert read.is_success and read.json()["score"] == 99.7, (index, read.status_code)
        link = client.post(path + "/student", json=dict(student_id=student, revision=1))
        assert link.is_success, (index, link.status_code)
        result = client.post(path + "/approve", json=dict(confirmed=True, revision=2))
        assert result.is_success and result.json()["score"] == 99.7, (index, result.status_code)
        if index % 100 == 0:
            print(f"{index}/{size} aprobadas", flush=True)
    review = perf_counter() - start
    response = client.get("/api/batches/" + batch["id"] + "/results")
    assert response.is_success, response.status_code
    report = response.json()
    assert report["total"] == size
    assert all(row["score"] == 99.7 for row in report["results"])
    print(f"{size} hojas, revisión automática {review:.2f} s, {size} notas verificadas", flush=True)
