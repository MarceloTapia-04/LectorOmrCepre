"""Medición opcional del flujo HTTP completo en MySQL temporal."""

from pathlib import Path
from time import perf_counter

import pymupdf
import pytest
from test_workflow import TEACHER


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
    for sheet, student in zip(batch["sheets"], students, strict=True):
        path = "/api/sheets/" + sheet["id"]
        assert client.get(path).json()["score"] == 99.7
        assert client.post(path + "/student", json=dict(student_id=student, revision=1)).is_success
        result = client.post(path + "/approve", json=dict(confirmed=True, revision=2))
        assert result.is_success and result.json()["score"] == 99.7
    review = perf_counter() - start
    report = client.get("/api/batches/" + batch["id"] + "/results").json()
    assert report["total"] == size
    assert all(row["score"] == 99.7 for row in report["results"])
    print(f"{size} hojas, revisión automática {review:.2f} s, {size} notas verificadas", flush=True)
