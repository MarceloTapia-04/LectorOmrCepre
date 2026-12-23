import csv
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass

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
        legacy_code = not re.fullmatch("[0-9]{8}", parts[0].strip())
        if (legacy_code and not parts[1].strip()) or re.fullmatch("[0-9]{8}", parts[1].strip()):
            return StudentItem(code=parts[0], dni=parts[1], name=parts[2])
        return StudentItem(code=parts[0], name=parts[1], career=parts[2])
    raise HTTPException(400, f"Fila {number}. Revise las columnas de DNI, nombre y carrera.")


def validate_student(item, number, seen):
    code, dni, name = item.code.strip(), item.dni.strip(), item.name.strip()
    if not name or len(name) > 160 or not (code or dni) or len(code) > 30:
        raise HTTPException(400, f"Fila {number}. Indique el DNI y un nombre de hasta 160 caracteres.")
    if dni and not re.fullmatch("[0-9]{8}", dni):
        raise HTTPException(400, f"Fila {number}. El DNI debe tener ocho dígitos.")
    dni = dni or (code if re.fullmatch("[0-9]{8}", code) else "")
    if any(char in name + code for char in '\r\n\t;"'):
        raise HTTPException(400, f"Fila {number}. Revise los separadores y las comillas.")
    for field, value in (("DNI", dni), ("Código", normalize_code(code))):
        if not value:
            continue
        previous = seen.setdefault((field, value), number)
        if previous != number:
            raise HTTPException(400, f"{field} repetido en las filas {previous} y {number}.")
    return code, dni, name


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


def check_registered_career(current, requested, *, row=None):
    if current and current != requested:
        prefix = f"Fila {row}. " if row is not None else ""
        raise HTTPException(409, f"{prefix}La carrera de inscripción ({current}) no se puede cambiar ni borrar.")


def set_career(student_id: int, career: str):
    with database() as db, db.cursor() as cursor:
        cursor.execute("SELECT Nombre FROM CarreraAdmision WHERE Nombre=%s", (career.strip(),))
        item = cursor.fetchone()
        if not item:
            raise HTTPException(400, "Seleccione una carrera del catálogo UNU.")
        cursor.execute("SELECT Carrera FROM Alumno WHERE AlumnoId=%s AND Activo=1 FOR UPDATE", (student_id,))
        student = cursor.fetchone()
        if not student:
            raise HTTPException(404, "El estudiante ya no está activo.")
        check_registered_career(student["Carrera"], item["Nombre"])
        cursor.execute("UPDATE Alumno SET Carrera=%s WHERE AlumnoId=%s", (item["Nombre"], student_id))
        db.commit()


@dataclass
class RosterChange:
    action: str
    number: int | None
    student_id: int | None
    code: str
    dni: str | None
    name: str
    career: str | None

    def values(self):
        return self.code, self.dni, self.name, self.career


def plan_roster(cursor, request, *, saving):
    # Al confirmar se vuelve a calcular el plan con el padrón bloqueado.
    cursor.execute(SELECT_ROWS + " ORDER BY a.AlumnoId" + (" FOR UPDATE OF a" if saving else ""))
    existing = cursor.fetchall()
    version = snapshot(existing)["version"]
    if request.version is not None and request.version != version:
        raise HTTPException(409, "El padrón cambió. Cierre y vuelva a abrir la lista antes de guardar.")
    codes = {normalize_code(r["Codigo"]): r for r in existing if r["Codigo"]}
    documents = {r["Dni"]: r for r in existing if r["Dni"]}
    cursor.execute("SELECT Nombre FROM CarreraAdmision")
    careers = {normalize_code(r["Nombre"]): r["Nombre"] for r in cursor.fetchall()}
    items = request.students_text.splitlines() if request.students_text is not None else request.students or []
    seen, used = {}, set()
    changes, errors = [], []
    for number, raw in enumerate(items, 1):
        if isinstance(raw, str) and (not raw.strip() or raw.lstrip().startswith("#")):
            continue
        try:
            item = parse_line(raw, number) if isinstance(raw, str) else raw
            code, dni, name = validate_student(item, number, seen)
            by_code = codes.get(normalize_code(code))
            by_dni = documents.get(dni)
            previous = by_code or by_dni
            student_id = previous["AlumnoId"] if previous else None
            if (by_code and by_dni and by_code != by_dni) or student_id in used:
                raise HTTPException(409, f"Fila {number}. El código y el DNI corresponden a registros distintos.")
            if previous and previous["Dni"]:
                if dni and dni != previous["Dni"]:
                    raise HTTPException(409, f"Fila {number}. El DNI no coincide con el registro del padrón.")
                dni = previous["Dni"]
            if not dni and not previous:
                raise HTTPException(400, f"Fila {number}. Indique un DNI de ocho dígitos.")
            career = previous["Carrera"] if previous else None
            if item.career is not None:
                supplied = item.career.strip()
                career = careers.get(normalize_code(supplied))
                if supplied and not career:
                    raise HTTPException(400, f"Fila {number}. La carrera «{supplied}» no figura en el catálogo UNU.")
            change = RosterChange("add", number, student_id, dni or code, dni or None, name, career)
            if previous:
                check_registered_career(previous["Carrera"], career, row=number)
                used.add(student_id)
                old = (previous["Codigo"], previous["Dni"], previous["NombreCompleto"], previous["Carrera"])
                if previous["Activo"] and old == change.values():
                    continue
                change.action = "update" if previous["Activo"] else "reactivate"
            changes.append(change)
        except HTTPException as exc:
            if saving:
                raise
            errors.append(exc.detail)
    if not used and not changes and not errors:
        raise HTTPException(400, "El padrón debe incluir al menos un alumno.")
    if errors:
        # Una fila inválida podría pertenecer a un alumno activo. Evitar bajas engañosas.
        return version, [], errors
    for row in existing:
        if row["Activo"] and row["AlumnoId"] not in used:
            changes.append(RosterChange("deactivate", None, row["AlumnoId"], row["Codigo"] or "",
                                        row["Dni"], row["NombreCompleto"], row["Carrera"]))
    return version, changes, []


def preview_roster(request: StudentsUpdateRequest):
    with database() as db, db.cursor() as cursor:
        version, changes, errors = plan_roster(cursor, request, saving=False)
        return {"version": version, "changes": changes, "errors": errors}


def save_roster(request: StudentsUpdateRequest):
    with database() as db, db.cursor() as cursor:
        _, changes, _ = plan_roster(cursor, request, saving=True)
        for change in changes:
            try:
                if change.action == "deactivate":
                    cursor.execute("UPDATE Alumno SET Activo=0 WHERE AlumnoId=%s", (change.student_id,))
                elif change.student_id:
                    cursor.execute("UPDATE Alumno SET Codigo=%s, Dni=%s, NombreCompleto=%s, Carrera=%s, Activo=1 "
                                   "WHERE AlumnoId=%s", (*change.values(), change.student_id))
                else:
                    cursor.execute("INSERT INTO Alumno (Codigo, Dni, NombreCompleto, Carrera) VALUES (%s,%s,%s,%s)",
                                   change.values())
            except pymysql.IntegrityError as exc:
                raise HTTPException(409, f"Fila {change.number}. Revise el código y el DNI del alumno.") from exc
        cursor.execute(SELECT_ROWS + " WHERE a.Activo=1 ORDER BY a.AlumnoId")
        result = snapshot(cursor.fetchall())
        db.commit()
        return result
