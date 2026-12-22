"""Evaluaciones y registro transaccional. La cuenta y el padrón siempre proceden de MySQL."""

from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
from uuid import uuid4

import pymysql
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import admin, auth, roster

router = APIRouter(prefix="/api")
manager = APIRouter(prefix="/api/admin", dependencies=[Depends(auth.administrator)])


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Query:
    def __init__(self, cursor):
        self.cursor = cursor

    def run(self, sql, *args):
        self.cursor.execute(sql.replace("?", "%s"), args)
        return self.cursor.rowcount

    def rows(self, sql, *args):
        self.run(sql, *args)
        return [dict(row) for row in self.cursor.fetchall()]

    def one(self, sql, *args, lock=False):
        rows = self.rows(sql + (" FOR UPDATE" if lock else ""), *args)
        return rows[0] if rows else None


@contextmanager
def transaction():
    with auth.database() as db, db.cursor() as cursor:
        try:
            yield Query(cursor)
            db.commit()
        except pymysql.IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Registro duplicado o en conflicto. Actualice la vista.") from exc
        except Exception:
            db.rollback()
            raise


class Evaluation(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    exam_date: date


class Assignment(BaseModel):
    teacher: int
    students: list[int] = Field(min_length=1, max_length=2000)


class Publication(BaseModel):
    kind: str = Field(pattern="^T0[1-5]$")
    answers: str = Field(min_length=1, max_length=140, pattern="^[A-E-]+$")
    topics: dict[str, int] = Field(default_factory=dict)


def evaluation(q, eid, active=True):
    row = q.one("SELECT EvaluacionId AS id, Nombre AS title, FechaEvaluacion AS exam_date, Activa AS active FROM Evaluacion WHERE EvaluacionId=?", eid, lock=active)
    if not row:
        raise HTTPException(404, "Evaluación no encontrada.")
    if active and not row["active"]:
        raise HTTPException(409, "La evaluación está cerrada.")
    return row


@manager.post("/evaluations")
def create(data: Evaluation):
    if not data.title.strip():
        raise HTTPException(400, "Indique el nombre del simulacro.")
    eid = uuid4().hex
    with transaction() as q:
        q.run(
            "INSERT INTO Evaluacion(EvaluacionId,Nombre,FechaEvaluacion) VALUES(?,?,?)",
            eid,
            data.title.strip(),
            data.exam_date.isoformat(),
        )
    return {"id": eid}


@manager.put("/evaluations/{eid}/status")
def status(eid: str, active: bool):
    with transaction() as q:
        evaluation(q, eid, False)
        q.run("UPDATE Evaluacion SET Activa=? WHERE EvaluacionId=?", int(active), eid)
    return {"active": active}


@manager.post("/evaluations/{eid}/keys")
def publish(eid: str, data: Publication, user=Depends(auth.current_user)):
    answers = data.answers.rstrip("-")
    count = len(answers.replace("-", ""))
    if not count:
        raise HTTPException(400, "Configure al menos una respuesta para publicar la clave.")
    if data.topics and (
        sum(data.topics.values()) != count
        or any(not name.strip() or len(name) > 80 or count < 1 for name, count in data.topics.items())
    ):
        raise HTTPException(400, f"Los temas deben sumar {count} respuestas configuradas y tener cantidades positivas.")
    topics = json.dumps(data.topics, ensure_ascii=False)
    with transaction() as q:
        evaluation(q, eid)
        prior = latest(q, eid, data.kind)
        if prior and prior["answers"] == answers and json.loads(prior["topics"]) == data.topics:
            return {"version": prior["version"]}
        version = prior["version"] + 1 if prior else 1
        q.run(
            "INSERT INTO ClaveExamen (EvaluacionId,CodigoTipo,VersionClave,Respuestas,AutorId,PublicadaEn,Temas) VALUES(?,?,?,?,?,?,?)",
            eid,
            data.kind,
            version,
            answers,
            user["id"],
            now(),
            topics,
        )
    return {"version": version}


def latest(q, eid, kind):
    return q.one(
        "SELECT VersionClave AS version,Respuestas AS answers,Temas AS topics FROM ClaveExamen WHERE EvaluacionId=? AND CodigoTipo=? ORDER BY VersionClave DESC LIMIT 1", eid, kind
    )


@manager.post("/evaluations/{eid}/assignments")
def assign(eid: str, data: Assignment):
    ids = sorted(set(data.students))
    with transaction() as q:
        evaluation(q, eid)
        if not q.one("SELECT UsuarioId FROM CuentaDocente WHERE UsuarioId=? AND Activo=1 FOR SHARE", data.teacher):
            raise HTTPException(400, "Seleccione un docente activo.")
        placeholders = ",".join("?" for _ in ids)
        students = q.rows(
            "SELECT a.AlumnoId AS id,c.Nombre AS career,c.CodigoTipo AS kind "
            "FROM Alumno a LEFT JOIN CarreraAdmision c ON c.Nombre=a.Carrera "
            f"WHERE a.Activo=1 AND a.AlumnoId IN ({placeholders}) ORDER BY a.AlumnoId FOR SHARE OF a",
            *ids,
        )
        if len(students) != len(ids):
            raise HTTPException(400, "Hay estudiantes que no están activos.")
        if any(not s["kind"] for s in students):
            raise HTTPException(400, "Registre la carrera de los estudiantes antes de asignarlos.")
        if q.one(
            f"SELECT AlumnoId FROM AsignacionAlumno WHERE EvaluacionId=? AND AlumnoId IN ({placeholders}) LIMIT 1",
            eid, *ids,
        ):
            raise HTTPException(409, "Hay un alumno ya asignado en esta evaluación.")
        q.cursor.executemany(
            "INSERT INTO AsignacionAlumno (EvaluacionId,AlumnoId,DocenteId,Carrera,CodigoTipo) VALUES(%s,%s,%s,%s,%s)",
            [(eid, s["id"], data.teacher, s["career"], s["kind"]) for s in students],
        )
    return {"assigned": len(ids)}


@manager.delete("/evaluations/{eid}/assignments/{sid}")
def unassign(eid: str, sid: int):
    with transaction() as q:
        evaluation(q, eid)
        if q.one("SELECT HojaId FROM HojaRespuesta WHERE EvaluacionId=? AND AlumnoId=?", eid, sid):
            raise HTTPException(409, "Desvincule primero la hoja del estudiante.")
        q.run("DELETE FROM AsignacionAlumno WHERE EvaluacionId=? AND AlumnoId=?", eid, sid)
    return {"ok": True}


@router.get("/evaluations")
def catalog(user=Depends(auth.current_user)):
    teacher = user["role"] == "Docente"
    with transaction() as q:
        result = q.rows("SELECT EvaluacionId AS id,Nombre AS title,FechaEvaluacion AS exam_date,Activa AS active FROM Evaluacion ORDER BY FechaEvaluacion DESC,Nombre")
        for item in result:
            eid = item["id"]
            item["assignments"] = q.rows(
                "SELECT EvaluacionId AS evaluation,AlumnoId AS student,DocenteId AS teacher,Carrera AS career,CodigoTipo AS kind FROM AsignacionAlumno WHERE EvaluacionId=?" + (" AND DocenteId=?" if teacher else ""),
                eid,
                *([user["id"]] if teacher else []),
            )
            allowed = {a["kind"] for a in item["assignments"]}
            keys = q.rows(
                "SELECT CodigoTipo AS kind,MAX(VersionClave) AS version FROM ClaveExamen WHERE EvaluacionId=? GROUP BY CodigoTipo", eid
            )
            item["topics"] = {
                k["kind"]: json.loads(latest(q, eid, k["kind"])["topics"])
                for k in keys
                if not teacher or k["kind"] in allowed
            }
            item["keys"] = {k["kind"]: k["version"] for k in keys if not teacher or k["kind"] in allowed}
    return [e for e in result if not teacher or e["assignments"]]


def allowed_students(eid, kind, owner, student_id=None):
    sql = (
        roster.SELECT_ROWS
        + " JOIN AsignacionAlumno aa ON aa.AlumnoId=a.AlumnoId "
        "WHERE a.Activo=1 AND aa.EvaluacionId=? AND aa.CodigoTipo=? AND aa.DocenteId=?"
    )
    args = [eid, kind, owner]
    if student_id is not None:
        sql += " AND a.AlumnoId=?"
        args.append(student_id)
    with transaction() as q:
        rows = q.rows(sql + " ORDER BY a.AlumnoId", *args)
    return roster.snapshot(rows)["students"]


def check_batch(q, batch):
    evaluation(q, batch.evaluation)
    if not q.one(
        "SELECT AlumnoId AS student FROM AsignacionAlumno WHERE EvaluacionId=? AND DocenteId=? AND CodigoTipo=?",
        batch.evaluation,
        batch.owner_id,
        batch.exam_type,
    ):
        raise HTTPException(403, "No tiene alumnos asignados para este tipo.")


def record(q, sheet, user, action, reason, payload):
    q.run(
        "INSERT INTO HistorialHoja (HistorialId,HojaId,Revision,UsuarioId,NombreUsuario,RegistradoEn,Accion,Motivo,DatosRevision) VALUES (?,?,?,?,?,?,?,?,?)",
        uuid4().hex,
        sheet.id,
        sheet.revision,
        user["id"],
        user["name"],
        now(),
        action,
        reason,
        payload,
    )


def save_sheet(q, batch, sheet, payload, user, action, reason=""):
    if sheet.student_id is not None:
        if not q.one(
            "SELECT AlumnoId AS student FROM AsignacionAlumno WHERE EvaluacionId=? AND DocenteId=? AND AlumnoId=? AND CodigoTipo=?",
            batch.evaluation,
            batch.owner_id,
            sheet.student_id,
            batch.exam_type,
        ):
            raise HTTPException(409, "El estudiante no pertenece a la asignación vigente.")
        if q.one(
            "SELECT HojaId FROM HojaRespuesta WHERE EvaluacionId=? AND AlumnoId=? AND CodigoTipo=? AND HojaId<>?",
            batch.evaluation,
            sheet.student_id,
            batch.exam_type,
            sheet.id,
        ):
            raise HTTPException(409, "El alumno ya tiene una hoja en este simulacro y tipo.")
    values = (sheet.student_id, int(sheet.status == "approved"), sheet.score, sheet.student_name, payload)
    if sheet.revision == 0:
        q.run(
            "INSERT INTO HojaRespuesta (HojaId,LoteId,Posicion,EvaluacionId,CodigoTipo,DocenteId,Revision,AlumnoId,Aprobada,Nota,NombreAlumno,DatosLectura) "
            "VALUES(?,?,?,?,?,?,1,?,?,?,?,?)",
            sheet.id,
            batch.id,
            sheet.position,
            batch.evaluation,
            batch.exam_type,
            batch.owner_id,
            *values,
        )
    elif not q.run(
        "UPDATE HojaRespuesta SET AlumnoId=?,Aprobada=?,Nota=?,NombreAlumno=?,DatosLectura=?,Revision=Revision+1 "
        "WHERE HojaId=? AND Revision=?",
        *values,
        sheet.id,
        sheet.revision,
    ):
        raise HTTPException(409, "La hoja cambió en otra sesión. Vuelva a abrirla.")
    if sheet.status == "approved":
        q.run(
            "INSERT INTO ExamenRevisado (HojaId,AlumnoId,DocenteId,CodigoTipo,Nota,RevisadoEn) "
            "VALUES (?,?,?,?,?,UTC_TIMESTAMP(6))",
            sheet.id,
            sheet.student_id,
            batch.owner_id,
            batch.exam_type,
            sheet.score,
        )
    sheet.revision += 1
    record(
        q,
        sheet,
        user,
        action,
        reason,
        json.dumps({**json.loads(payload), "key_version": batch.version}, ensure_ascii=False),
    )


# Los alias mantienen el contrato de la API sin duplicar campos en MySQL.
BATCH_FIELDS = """b.LoteId AS id, b.EvaluacionId AS evaluation, b.DocenteId AS teacher,
 b.CodigoTipo AS kind, b.VersionClave AS version, b.CreadoEn AS created,
 e.Nombre AS title, e.Activa AS active"""
BATCH_QUERY = f"""SELECT {BATCH_FIELDS}, k.Respuestas AS answers
 FROM LoteExamen b JOIN Evaluacion e ON e.EvaluacionId=b.EvaluacionId
 JOIN ClaveExamen k ON k.EvaluacionId=b.EvaluacionId
 AND k.CodigoTipo=b.CodigoTipo AND k.VersionClave=b.VersionClave"""


def batches(owner=None):
    with transaction() as q:
        return q.rows(
            f"""SELECT {BATCH_FIELDS},s.total,s.approved,s.points
            FROM LoteExamen b JOIN Evaluacion e ON e.EvaluacionId=b.EvaluacionId
            JOIN (SELECT LoteId, COUNT(*) AS total, SUM(Aprobada) AS approved,
                  SUM(Nota*Aprobada) AS points FROM HojaRespuesta GROUP BY LoteId) s
            ON s.LoteId=b.LoteId """
            + ("WHERE b.DocenteId=? " if owner is not None else "")
            + "ORDER BY b.CreadoEn DESC",
            *([owner] if owner is not None else []),
        )


@manager.get("/evaluations/{eid}/sheets")
def results(eid: str):
    with transaction() as q:
        return q.rows(
            """SELECT s.HojaId AS id,s.NombreAlumno AS student_name,s.CodigoTipo AS kind,
            s.Aprobada AS approved,s.Nota AS score,s.Revision AS revision,
            b.DocenteId AS teacher,b.VersionClave AS version
            FROM HojaRespuesta s JOIN LoteExamen b ON b.LoteId=s.LoteId WHERE s.EvaluacionId=?
            ORDER BY b.CreadoEn,s.Posicion""",
            eid,
        )


@router.get("/history/{sheet_id}")
def history(sheet_id: str, user=Depends(auth.current_user)):
    with transaction() as q:
        row = q.one(
            "SELECT DocenteId AS teacher FROM HojaRespuesta WHERE HojaId=?", sheet_id
        )
        if not row or (user["role"] != "Administrador" and row["teacher"] != user["id"]):
            raise HTTPException(404, "Hoja no encontrada.")
        rows = q.rows("""SELECT HistorialId AS id,HojaId AS sheet,Revision AS revision,UsuarioId AS actor,
            NombreUsuario AS actor_name, RegistradoEn AS logged, Accion AS operation,
            Motivo AS reason, DatosRevision AS snapshot FROM HistorialHoja
            WHERE HojaId=? ORDER BY Revision""", sheet_id)
    previous = {}
    for row in rows:
        snap = json.loads(row.pop("snapshot"))
        current = {a["question"]: (a["answer"], a["state"]) for a in snap["answers"]}
        row["changes"] = [
            (i, previous[i][0], v[0]) for i, v in current.items() if i in previous and previous[i] != v
        ]
        row["version"] = snap["key_version"]
        row["score"] = snap["score"]
        row["student"] = snap["student_name"]
        previous = current
    return rows


@manager.get("/evaluations/{eid}/results.xlsx")
def export_results(eid: str, teacher: str = "", kind: str = ""):
    from io import BytesIO
    from fastapi import Response
    from openpyxl import Workbook

    names = {r["id"]: r["name"] for r in admin.teachers()}
    with transaction() as q:
        info = evaluation(q, eid, False)
        rows = q.rows(
            """SELECT b.DocenteId AS teacher,b.VersionClave AS version,s.CodigoTipo AS kind,
            s.NombreAlumno AS student_name,s.Nota AS score,s.DatosLectura AS payload
            FROM LoteExamen b JOIN HojaRespuesta s ON b.LoteId=s.LoteId
            WHERE b.EvaluacionId=? AND s.Aprobada=1 ORDER BY s.NombreAlumno""",
            eid,
        )
    book = Workbook()
    page = book.active
    page.title = "Aprobadas"
    page.append(
        ["Evaluación", "Fecha", "Docente", "Tipo", "Versión de clave", "Código o DNI", "Alumno", "Nota"]
    )
    for row in rows:
        if teacher and teacher != str(row["teacher"]) or kind and kind != row["kind"]:
            continue
        page.append(
            [
                info["title"],
                info["exam_date"],
                names.get(row["teacher"]),
                row["kind"],
                row["version"],
                json.loads(row["payload"])["student_code"],
                row["student_name"],
                float(row["score"]),
            ]
        )
        for cell in page[page.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"
    if page.max_row < 2:
        raise HTTPException(400, "No hay hojas aprobadas para el filtro.")
    page.freeze_panes = "A2"
    page.auto_filter.ref = page.dimensions
    for col, width in zip("ABCDEFGH", [36, 15, 32, 10, 20, 22, 42, 12]):
        page.column_dimensions[col].width = width
    output = BytesIO()
    book.save(output)
    return Response(
        output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=aprobadas.xlsx"},
    )
