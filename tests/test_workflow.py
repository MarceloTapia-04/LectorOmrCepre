from io import BytesIO
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import re

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import main, workflow

ADMIN = dict(id=1, name="Administración", role="Administrador")
TEACHER = dict(id=2, name="Docente", role="Docente")


def test_index_reloads_assets_when_the_application_changes():
    with TestClient(main.app) as client:
        response = client.get("/", headers={"If-Modified-Since": "Wed, 01 Jan 2050 00:00:00 GMT"})
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assets = re.findall(r'(?:src|href)="(/[^"]+\.(?:js|css)\?v=[0-9a-f]+)"', response.text)
        assert {url.split("?")[0] for url in assets} == {
            "/app.js", "/admin.js", "/workflow.js", "/app.css", "/admin.css",
        }
        for url in assets:
            asset = client.get(url)
            assert asset.is_success
            assert url.endswith(sha256(asset.content).hexdigest()[:16])


def configure(c):
    url = "/api/admin/evaluations"
    eid = c.post(url, json={"title": "Prueba", "exam_date": "2027-01-06"}).json()["id"]
    url += "/" + eid
    assignment = dict(students=[1], teacher=2)
    assert c.post(url + "/assignments", json=assignment).is_success
    assert c.post(url + "/assignments", json=assignment).status_code == 409
    assert c.post(url + "/keys", json=dict(kind="T01", answers="A" * 140)).json()["version"] == 1
    return eid


def upload(c, eid):
    pdf = Path("app/static/ficha-omr.pdf").read_bytes()
    r = c.post("/api/batches", files={"files": ("test.pdf", pdf)}, data=dict(exam_type="T01", evaluation=eid))
    assert r.is_success, r.text[:300]
    return r.json()


def test_review(setup):
    c, user = setup
    eid = configure(c)
    user.update(TEACHER)
    assert len(c.get("/api/students", params=dict(evaluation=eid, kind="T01")).json()["students"]) == 1
    batch = upload(c, eid)
    b = "/api/batches/" + batch["id"]
    sid = batch["sheets"][0]["id"]
    s = "/api/sheets/" + sid
    assert c.get(s + "/image").content.startswith(b"\xff\xd8")
    assert c.get(s + "/source-image").content.startswith(b"\xff\xd8")
    with workflow.transaction() as q:
        assert q.one("SELECT COUNT(*) AS n FROM RespuestaHoja WHERE HojaId=?", sid)["n"] == 140
    assert c.post(s + "/approve", json={"revision": 1}).status_code == 400
    assert c.post(s + "/student", json=dict(student_id=2, revision=1)).status_code == 400
    assert c.post(s + "/student", json=dict(student_id=1, revision=1)).is_success
    assert c.post(s + "/read", json=dict(revision=2)).status_code == 409
    assert c.post(s + "/read", json=dict(revision=2, confirmed=True, threshold=180)).is_success
    answers = [
        dict(question=i + 1, answer=a, state="manual" if a else "blank")
        for i, a in enumerate(["A"] * 100 + ["B"] * 30 + [""] * 10)
    ]
    edit = c.post(s + "/answers", json=dict(revision=3, answers=answers, reason="Cotejo con original"))
    assert edit.json()["score"] == 99.7
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: c.post(s + "/approve", json=dict(confirmed=True, revision=4)), range(2))
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert c.post(s + "/student", json=dict(revision=5)).status_code == 409
    with workflow.transaction() as q:
        assert float(q.one("SELECT Nota FROM ResultadoEvaluacion WHERE HojaId=?", sid)["Nota"]) == 99.7
    assert c.get(b + "/results").json()["total"] == 1
    assert c.get("/api/batches").json()[0]["approved"] == 1
    assert load_workbook(BytesIO(c.get(b + "/export.xlsx").content))["Identificación"]["B3"].value == 1
    user.update(id=3)
    for url in (b, b + "/results", b + "/export.xlsx", s, s + "/image", "/api/history/" + sid):
        assert c.get(url).status_code == 404
    user.update(ADMIN)
    a = "/api/admin/evaluations/" + eid
    assert c.patch("/api/admin/students/1/career", json={"career": "Derecho"}).status_code == 409
    assert c.post("/api/students", json={"students_text": "80000001;Uno;Derecho"}).status_code == 409
    with workflow.transaction() as q:
        assignment = q.one("SELECT Carrera,CodigoTipo FROM AsignacionAlumno WHERE EvaluacionId=? AND AlumnoId=1", eid)
        assert assignment == {"Carrera": "Agronomía", "CodigoTipo": "T01"}
    assert c.post(a + "/keys", json=dict(kind="T01", answers="C" * 140)).json()["version"] == 2
    assert load_workbook(BytesIO(c.get(a + "/results.xlsx").content)).active["H2"].value == 99.7
    user.update(TEACHER)
    assert c.get(b).json()["key"]["1"] == "A"
    another = upload(c, eid)
    assert another["version"] == 2
    assert (
        c.post(
            "/api/sheets/" + another["sheets"][0]["id"] + "/student", json=dict(student_id=1, revision=1)
        ).status_code
        == 409
    )
    reopen = "/api/admin/sheets/" + sid + "/reopen"
    assert c.post(reopen, json=dict(revision=5, reason="Motivo")).status_code == 403
    user.update(ADMIN)
    assert c.post(reopen, json=dict(revision=5, reason=" ")).status_code == 400
    assert c.post(reopen, json=dict(revision=5, reason="Revisar hoja")).is_success
    assert c.get("/api/history/" + sid).json()[-1]["reason"] == "Revisar hoja"
    with workflow.transaction() as q:
        assert not q.one("SELECT Nota FROM ExamenRevisado WHERE HojaId=?", sid)
    assert c.get(a + "/results.xlsx").status_code == 400
    assert c.put(a + "/status?active=false").is_success
    user.update(TEACHER)
    assert c.post(s + "/approve", json=dict(confirmed=True, revision=6)).status_code == 409
    assert c.get(b).json()["sheets"][0]["status"] == "review"


def test_regrade(setup):
    c, user = setup
    eid = configure(c)
    url = "/api/admin/evaluations/" + eid
    key = dict(kind="T01", answers="B" * 140, topics={"Letras": 60})
    assert c.post(url + "/keys", json=key).status_code == 400
    user.update(TEACHER)
    batch = upload(c, eid)
    sid = batch["sheets"][0]["id"]
    s = "/api/sheets/" + sid
    assert c.post(s + "/student", json=dict(student_id=1, revision=1)).is_success
    assert c.post(s + "/approve", json=dict(revision=2, confirmed=True)).is_success
    user.update(ADMIN)
    key["topics"]["Matemática"] = 80
    assert c.post(url + "/keys", json=key).json()["version"] == 2
    reopen = "/api/admin/sheets/" + sid + "/reopen"
    assert c.post(reopen, json=dict(revision=3, reason="Clave rectificada", target_version=2)).is_success
    user.update(TEACHER)
    new = c.get(s).json()
    assert new["batch_id"] != batch["id"]
    assert c.get("/api/batches/" + new["batch_id"]).json()["version"] == 2
    history = c.get("/api/history/" + sid).json()
    assert [h["version"] for h in history] == [1, 1, 1, 2]
    assert c.post(s + "/approve", json=dict(revision=4, confirmed=True)).is_success


def test_partial_key_and_area_from_roster(setup):
    c, user = setup
    roster = c.get("/api/students").json()
    saved = c.post("/api/students", json={
        "version": roster["version"],
        "students_text": "80000001;Uno;Agronomía\n80000002;Dos;",
    })
    assert saved.is_success, saved.text
    assert saved.json()["students"][1]["kind"] is None
    assert c.patch("/api/admin/students/2/career", json={"career": "Carrera inexistente"}).status_code == 400
    assert c.patch("/api/admin/students/2/career", json={"career": "Ingeniería Civil"}).status_code == 204
    student = c.get("/api/students").json()["students"][1]
    assert student["code"] == student["dni"] == "80000002"
    assert student["kind"] == "T04"

    eid = c.post("/api/admin/evaluations", json={"title": "Parcial", "exam_date": "2027-01-07"}).json()["id"]
    url = "/api/admin/evaluations/" + eid
    assert c.post(url + "/assignments", json=dict(students=[1, 2], teacher=2)).json() == {"assigned": 2}
    evaluation = c.get("/api/evaluations").json()[0]
    assert {a["student"]: a["kind"] for a in evaluation["assignments"]} == {1: "T01", 2: "T04"}

    saved_key = c.post("/api/answer-key", json={"key": {"1": "A", "3": "C"}})
    assert saved_key.json()["count"] == 2
    assert c.get("/api/answer-key").json()["key"] == {"1": "A", "3": "C"}
    assert c.post(url + "/keys", json={"kind": "T01", "answers": "A-C", "topics": {"Letras": 2}}).is_success
    assert c.post("/api/answer-key", json={"key": {}}).json()["count"] == 0
    user.update(TEACHER)
    batch = upload(c, eid)
    assert batch["key"] == {"1": "A", "3": "C"}
    sid = batch["sheets"][0]["id"]
    answers = [dict(question=i, answer=a, state="manual" if a else "blank")
               for i, a in enumerate(["A", "B", "C"] + [""] * 137, 1)]
    edit = c.post(f"/api/sheets/{sid}/answers", json=dict(revision=1, answers=answers, reason="Validar clave parcial"))
    assert edit.json()["score"] == 2
