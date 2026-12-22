"""Casos controlados en el formulario oficial. Los escaneos privados se prueban aparte."""

from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from openpyxl import load_workbook
from test_workflow import TEACHER


@pytest.fixture(scope="module")
def marked_files():
    # Coordenadas medidas en la plantilla, independientes del detector bajo prueba.
    with pymupdf.open("app/static/ficha-omr.pdf") as pdf:
        page = pdf[0]
        sx, sy = page.rect.width / 1280, page.rect.height / 920
        # P1 A, P2 B tenue, P3 CD, P4 a P139 vacías, P140 E.
        for x, y, gray in [(632, 196, 0), (652, 216, 0.45), (672, 236, 0), (692, 236, 0), (1191, 877, 0)]:
            page.draw_circle((x * sx, y * sy), 7 * sx, color=None, fill=(gray,))
        image = page.get_pixmap(matrix=pymupdf.Matrix(1, 1))
        return [
            ("files", ("ficha.pdf", pdf.tobytes())),
            ("files", ("ficha.jpg", image.tobytes("jpg"))),
            ("files", ("ficha.png", image.tobytes("png"))),
        ]


@pytest.mark.parametrize(
    ("kind", "career"),
    [
        ("T01", "Agronomía"),
        ("T02", "Enfermería"),
        ("T03", "Contabilidad"),
        ("T04", "Ingeniería Civil"),
        ("T05", "Derecho"),
    ],
)
def test_areas_and_formats(setup, marked_files, kind, career):
    client, user = setup
    assert client.patch("/api/admin/students/2/career", json={"career": career}).is_success
    url = "/api/admin/evaluations"
    eid = client.post(url, json={"title": kind, "exam_date": "2027-01-06"}).json()["id"]
    url += "/" + eid
    assert client.post(url + "/assignments", json=dict(students=[2], teacher=2)).is_success
    key = "ABC" + "A" * 136 + "E"
    assert client.post(url + "/keys", json=dict(kind=kind, answers=key)).is_success
    user.update(TEACHER)
    response = client.post("/api/batches", files=marked_files, data=dict(exam_type=kind, evaluation=eid))
    assert response.is_success
    batch = response.json()
    assert len(batch["sheets"]) == 3 and batch["exam_type"] == kind
    expected = [("A", "ok"), ("B", "ok"), ("CD", "multiple")] + [("", "blank")] * 136 + [("E", "ok")]
    for sheet in batch["sheets"]:
        path = "/api/sheets/" + sheet["id"]
        initial = client.get(path).json()
        assert initial["score"] == 1.99
        assert initial["answers"][1]["state"] == "blank"
        reread = client.post(path + "/read", json=dict(revision=1, confirmed=True, threshold=120)).json()
        assert [(a["answer"], a["state"]) for a in reread["answers"]] == expected, sheet["source_name"]
        assert reread["score"] == 2.99
    assert client.post(path + "/student", json=dict(student_id=2, revision=2)).is_success
    assert client.post(path + "/approve", json=dict(revision=3)).status_code == 409
    assert client.post(path + "/approve", json=dict(confirmed=True, revision=3)).is_success
    book = load_workbook(BytesIO(client.get(f"/api/batches/{batch['id']}/export.xlsx").content))
    assert book["Identificación"]["B2"].value == kind
    assert book["Resumen"]["G2"].value == 2.99
    assert book["Detalle por Pregunta"]["H4"].value == "INCORRECTA"


def test_demo_score_and_teacher_isolation(setup):
    from test_workflow import configure

    client, user = setup
    eid = configure(client)
    user.update(TEACHER)
    pdf = Path("documentacion/demostracion/Ficha-demo.pdf").read_bytes()
    batch = client.post(
        "/api/batches", files={"files": ("demo.pdf", pdf)}, data=dict(exam_type="T01", evaluation=eid)
    ).json()
    sheet = batch["sheets"][0]
    assert (sheet["correct_count"], sheet["incorrect_count"], sheet["blank_count"], sheet["score"]) == (
        100,
        30,
        10,
        99.7,
    )
    path = "/api/sheets/" + sheet["id"]
    user.update(id=3)
    assert client.post(path + "/student", json=dict(student_id=1, revision=1)).status_code == 404
    assert client.post(path + "/approve", json=dict(confirmed=True, revision=1)).status_code == 404
    user.update(TEACHER)
    assert client.post(path + "/student", json=dict(student_id=1, revision=1)).is_success
    assert client.post(path + "/approve", json=dict(confirmed=True, revision=2)).is_success
    book = load_workbook(BytesIO(client.get(f"/api/batches/{batch['id']}/export.xlsx").content))
    assert book["Resumen"]["G2"].value == book["Respuestas Marcadas (P1-P140)"]["D3"].value == 99.7
    detail = book["Detalle por Pregunta"]
    assert (
        round(sum(row[0] for row in detail.iter_rows(min_row=2, min_col=9, max_col=9, values_only=True)), 2)
        == 99.7
    )
