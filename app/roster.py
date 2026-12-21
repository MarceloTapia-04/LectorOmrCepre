import csv
import hashlib
import json
import re
import unicodedata

import pymysql
from fastapi import HTTPException
from pydantic import BaseModel

from app.auth import database


class StudentItem(BaseModel):
    code: str = ""
    dni: str = ""
    name: str = ""
    career: str | None = None


class StudentsUpdateRequest(BaseModel):
    students_text: str | None = None
    students: list[StudentItem] | None = None
    version: str | None = None


def normalize_code(code):
    # La columna Codigo usa la intercalación de MySQL que ignora tildes y mayúsculas.
    return "".join(c for c in unicodedata.normalize("NFD", code.casefold()) if not unicodedata.combining(c))


def parse_line(line, number):
    line = line.lstrip("\ufeff")
    if "\t" in line or ";" in line:
        delimiter = "\t" if "\t" in line else ";"
        try:
            parts = next(csv.reader([line], delimiter=delimiter, strict=True))
        except csv.Error as exc:
            raise HTTPException(400, f"Fila {number}. Revise las comillas.") from exc
    elif " - " in line:
        parts = line.split(" - ", 1)
    elif "," in line:
        parts = line.split(",", 1)
    else:
        parts = line.split(maxsplit=1)
    if len(parts) == 2:
        return StudentItem(code=parts[0], name=parts[1])
    if len(parts) == 3:
        if not parts[1].strip() or re.fullmatch("[0-9]{8}", parts[1].strip()):
            return StudentItem(code=parts[0], dni=parts[1], name=parts[2])
        return StudentItem(code=parts[0], name=parts[1], career=parts[2])
    raise HTTPException(400, f"Fila {number}. Revise las columnas de DNI, nombre y carrera.")


def validate_roster(request):
    rows = []
    seen = {}
    if request.students_text is not None:
        items = ((n, parse_line(line, n)) for n, line in enumerate(request.students_text.splitlines(), 1)
                 if line.strip() and not line.lstrip().startswith("#"))
    else:
        items = enumerate(request.students or [], 1)
    for number, item in items:
        code, dni, name = item.code.strip(), item.dni.strip(), item.name.strip()
        if not name or len(name) > 160 or not (code or dni) or len(code) > 30:
            raise HTTPException(400, f"Fila {number}. Indique nombre (hasta 160 caracteres) y código (hasta 30) o DNI.")
        if dni and not re.fullmatch("[0-9]{8}", dni):
            raise HTTPException(400, f"Fila {number}. El DNI debe tener ocho dígitos.")
        dni = dni or (code if re.fullmatch("[0-9]{8}", code) else "")
        if any(char in name + code for char in '\r\n\t;"'):
            raise HTTPException(400, f"Fila {number}. Revise los separadores y las comillas.")
        for field, value in (("Código", normalize_code(code)), ("DNI", dni)):
            if not value:
                continue
            previous = seen.get((field, value))
            if previous:
                raise HTTPException(400, f"{field} repetido en las filas {previous} y {number}.")
            seen[field, value] = number
        rows.append((number, code, dni, name, item.career))
    if not rows:
        raise HTTPException(400, "El padrón debe incluir al menos un alumno.")
    return rows


def snapshot(rows):
    students = []
    for row in rows:
        if row["Activo"]:
            dni = row["Dni"] or ""
            code = dni or row["Codigo"] or ""
            name = row["NombreCompleto"]
            students.append({"id": row["AlumnoId"], "code": code, "dni": dni, "name": name,
                             "career": row["Carrera"], "kind": row["CodigoTipo"], "exam_type": row["Area"],
                             "label": f"{code} - {name}"})
    version = hashlib.sha256(json.dumps(students, sort_keys=True).encode()).hexdigest()
    return {"students": students, "version": version}


SELECT_ROWS = (
    "SELECT a.AlumnoId,a.Codigo,a.Dni,a.NombreCompleto,a.Activo,a.Carrera,c.CodigoTipo,t.Nombre AS Area "
    "FROM Alumno a LEFT JOIN CarreraAdmision c ON c.Nombre=a.Carrera "
    "LEFT JOIN TipoExamen t ON t.CodigoTipo=c.CodigoTipo"
)


def careers():
    with database() as db, db.cursor() as cursor:
        cursor.execute(
            "SELECT c.Nombre AS name,t.Nombre AS exam_type FROM CarreraAdmision c "
            "JOIN TipoExamen t ON t.CodigoTipo=c.CodigoTipo ORDER BY c.CodigoTipo,c.Nombre"
        )
        return list(cursor.fetchall())


def get_roster():
    with database() as db, db.cursor() as cursor:
        cursor.execute(SELECT_ROWS + " WHERE a.Activo=1 ORDER BY a.AlumnoId")
        return snapshot(cursor.fetchall())


def set_career(student_id: int, career: str):
    with database() as db, db.cursor() as cursor:
        cursor.execute("SELECT Nombre FROM CarreraAdmision WHERE Nombre=%s", (career.strip(),))
        item = cursor.fetchone()
        if not item:
            raise HTTPException(400, "Seleccione una carrera del catálogo UNU.")
        cursor.execute("SELECT AlumnoId FROM Alumno WHERE AlumnoId=%s AND Activo=1 FOR UPDATE", (student_id,))
        if not cursor.fetchone():
            raise HTTPException(404, "El estudiante ya no está activo.")
        cursor.execute("UPDATE Alumno SET Carrera=%s WHERE AlumnoId=%s", (item["Nombre"], student_id))
        db.commit()


def save_roster(request: StudentsUpdateRequest):
    rows = validate_roster(request)
    with database() as db, db.cursor() as cursor:
        cursor.execute(SELECT_ROWS + " ORDER BY a.AlumnoId FOR UPDATE OF a")
        existing = cursor.fetchall()
        if request.version is not None and request.version != snapshot(existing)["version"]:
            raise HTTPException(409, "El padrón cambió. Cierre y vuelva a abrir la lista antes de guardar.")
        codes = {normalize_code(r["Codigo"]): r["AlumnoId"] for r in existing if r["Codigo"]}
        documents = {r["Dni"]: r["AlumnoId"] for r in existing if r["Dni"]}
        previous_careers = {r["AlumnoId"]: r["Carrera"] for r in existing}
        cursor.execute("SELECT Nombre FROM CarreraAdmision")
        career_names = {normalize_code(r["Nombre"]): r["Nombre"] for r in cursor.fetchall()}
        used = set()
        for number, code, dni, name, career in rows:
            by_code = codes.get(normalize_code(code))
            by_dni = documents.get(dni)
            student_id = by_code or by_dni
            if (by_code and by_dni and by_code != by_dni) or student_id in used:
                raise HTTPException(409, f"Fila {number}. El código y el DNI entran en conflicto con otro registro.")
            if not dni and not student_id:
                raise HTTPException(400, f"Fila {number}. Indique un DNI de ocho dígitos.")
            career_name = previous_careers.get(student_id)
            if career is not None:
                career = career.strip()
                career_name = career_names.get(normalize_code(career))
                if career and career_name is None:
                    raise HTTPException(400, f"Fila {number}. Seleccione una carrera del catálogo UNU.")
            values = (dni or code, dni or None, name, career_name)
            try:
                if student_id:
                    cursor.execute("UPDATE Alumno SET Codigo=%s, Dni=%s, NombreCompleto=%s, Carrera=%s, Activo=1 "
                                   "WHERE AlumnoId=%s", (*values, student_id))
                else:
                    cursor.execute("INSERT INTO Alumno (Codigo, Dni, NombreCompleto, Carrera) VALUES (%s,%s,%s,%s)", values)
                    student_id = cursor.lastrowid
            except pymysql.IntegrityError as exc:
                raise HTTPException(409, f"Fila {number}. Revise el código y el DNI del alumno.") from exc
            used.add(student_id)
        removed = [(r["AlumnoId"],) for r in existing if r["Activo"] and r["AlumnoId"] not in used]
        if removed:
            cursor.executemany("UPDATE Alumno SET Activo=0 WHERE AlumnoId=%s", removed)
        cursor.execute(SELECT_ROWS + " WHERE a.Activo=1 ORDER BY a.AlumnoId")
        result = snapshot(cursor.fetchall())
        db.commit()
        return result
