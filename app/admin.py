from io import BytesIO

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field, SecretStr

from app import auth, roster

router = APIRouter(prefix="/api/admin", dependencies=[Depends(auth.administrator)])


@router.get("/careers")
def list_careers():
    return roster.careers()


class CareerUpdate(BaseModel):
    career: str = Field(min_length=1, max_length=120)


@router.patch("/students/{student_id}/career", status_code=204)
def update_career(student_id: int, data: CareerUpdate):
    roster.set_career(student_id, data.career)


class Teacher(BaseModel):
    dni: str = Field(pattern=r"^[0-9]{8}$")
    name: str = Field(min_length=1, max_length=160)
    active: bool
    password: SecretStr | None = Field(default=None, min_length=6, max_length=256)


def teachers():
    with auth.database() as db, db.cursor() as cursor:
        cursor.execute("SELECT UsuarioId AS id, Dni AS dni, NombreCompleto AS name, "
                       "Activo AS active FROM CuentaDocente ORDER BY NombreCompleto")
        return list(cursor.fetchall())


@router.post("/teachers")
def create_teacher(data: Teacher):
    if not data.password:
        raise HTTPException(400, "Indique una contraseña inicial.")
    return save_teacher(data, None)


@router.put("/teachers/{teacher_id}")
def update_teacher(teacher_id: int, data: Teacher):
    return save_teacher(data, teacher_id)


def save_teacher(data, teacher_id):
    if not data.name.strip() or data.dni == "00000000":
        raise HTTPException(400, "Indique un nombre y un DNI válido.")
    encoded = auth.password_hash(data.password.get_secret_value()) if data.password else None
    values = (data.dni, data.name.strip(), data.active, encoded)
    with auth.database() as db, db.cursor() as cursor:
        try:
            if teacher_id is None:
                cursor.execute("INSERT INTO CuentaDocente (Dni, NombreCompleto, Activo, ContrasenaHash, Rol) "
                               "VALUES (%s,%s,%s,%s,'Docente')", values)
                teacher_id = cursor.lastrowid
            else:
                cursor.execute("SELECT UsuarioId FROM CuentaDocente WHERE UsuarioId=%s FOR UPDATE", (teacher_id,))
                if not cursor.fetchone():
                    raise HTTPException(404, "Docente no encontrado.")
                cursor.execute("UPDATE CuentaDocente SET Dni=%s, NombreCompleto=%s, Activo=%s, "
                               "ContrasenaHash=COALESCE(%s,ContrasenaHash) WHERE UsuarioId=%s",
                               (*values, teacher_id))
        except pymysql.IntegrityError as exc:
            raise HTTPException(409, "Ya hay una cuenta con ese DNI.") from exc
        db.commit()
    if not data.active or encoded:
        auth.revoke_sessions(teacher_id)
    return {"id": teacher_id}


def summary(batches):
    staff = teachers()
    activity = [dict(b, type=b["kind"], points=float(b["points"])) for b in batches]
    return {"teachers": staff, "batches": activity}


def report(batches, exams):
    book = Workbook()
    book.remove(book.active)

    def table(title, columns, rows):
        page = book.create_sheet(title)
        page.append(columns)
        for row in rows:
            page.append(row)
            for cell in page[page.max_row]:
                if cell.data_type == "f":
                    cell.data_type = "s"
        for cell in page[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="102A43")
        page.auto_filter.ref = page.dimensions
        page.freeze_panes = "A2"
        for index, column in enumerate(page.columns, 1):
            width = max(len(str(cell.value or "")) for cell in column)
            page.column_dimensions[get_column_letter(index)].width = min(55, max(15, width + 5))

    data = summary(batches)
    names = {t["id"]: t["name"] for t in data["teachers"]}
    table("Docentes", ["DNI", "Nombre", "Estado"],
          [(t["dni"], t["name"], "Activo" if t["active"] else "Inactivo") for t in data["teachers"]])
    table("Estudiantes", ["Nombre", "Código (DNI)", "Tipo de examen", "Carrera"],
          [(s["name"], s["dni"], s["exam_type"], s["career"]) for s in roster.get_roster()["students"]])
    table("Tipos de examen", ["Código", "Nombre", "Clave"],
          [(e["code"], e["name"], e["count"]) for e in exams])
    table("Lotes", ["Evaluación","Clave","Docente", "Tipo", "Hojas", "Aprobadas", "Por revisar", "Nota media"],
          [(b["title"],b["version"],names.get(b["teacher"]), b["type"], b["total"], b["approved"], b["total"] - b["approved"],
            round(b["points"] / b["approved"], 2) if b["approved"] else None) for b in data["batches"]])
    output = BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=administracion-omr.xlsx"})
