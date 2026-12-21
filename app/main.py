from __future__ import annotations

import io
import json
import re
import shutil
import tempfile
from hashlib import sha256
from threading import Lock
from PIL import Image
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
import cv2
import pymupdf
import numpy as np
from fastapi import APIRouter, Depends, Form, Request, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import auth, roster, admin, workflow as flow
from app.grid import CANVAS_H, CANVAS_W, OPTIONS, center, detect_grid

import os
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
STATIC_DIR = ROOT / "app" / "static"


MAX_SHEETS = 2000
_WORKERS = min(8, max(4, os.cpu_count() or 4))


@dataclass
class Answer:
    question: int
    answer: str = ""
    state: str = "blank"
    confidence: float = 0.0
    scores: dict[str, float] = field(default_factory=dict)


@dataclass
class Sheet:
    id: str
    source_name: str
    page_number: int | None
    source_path: Path | None = None
    revision: int = 0
    position: int = 0
    corrected_path: Path | None = None
    status: str = "pending"
    threshold: int = 180
    student_id: int | None = None
    student_code: str = ""
    student_name: str = ""
    score: float = 0.0
    correct_count: int = 0
    incorrect_count: int = 0
    blank_count: int = 0
    answers: list[Answer] = field(default_factory=list)
    grid_calibration: list[dict[str, float]] | None = None


@dataclass
class Batch:
    id: str
    owner_id: int
    exam_type: str
    key: dict[int, str]
    evaluation: str
    version: int
    title: str
    active: bool = True
    sheets: list[Sheet] = field(default_factory=list)
    upload_lock: Lock = field(default_factory=Lock)



app = FastAPI(title="Lector OMR local")


class Change(BaseModel):
    revision: int = Field(ge=1)


class Review(Change):
    confirmed: bool = False


class Reason(Change):
    reason: str = Field(min_length=1, max_length=300)


class Reopening(Reason):
    target_version: int | None = None


class ReadRequest(Review):
    threshold: int = Field(default=180, ge=0, le=255)


class AnswerUpdateItem(BaseModel):
    question: int
    answer: str = ""
    state: str = "blank"
    confidence: float = Field(default=1.0, ge=0, le=1)


class AnswersUpdateRequest(Reason):
    answers: list[AnswerUpdateItem] = Field(min_length=140, max_length=140)


class AssignStudentRequest(Change):
    student_id: int | None = None
    code: str = ""
    name: str = ""
    student: str = ""


class AnswerKeyRequest(BaseModel):
    code: str = Field(default="T01", pattern=r"^T0[1-5]$")
    name: str | None = Field(default=None, max_length=120)
    key: dict[int, str] | None = None
    key_text: str | None = None


def parse_key_text(text: str) -> dict[int, str]:
    answers = {}
    for token in re.split(r"[,;\s]+", text.upper().strip()):
        if not token:
            continue
        numbered = re.fullmatch(r"([0-9]{1,3})[:.-]([A-E])", token)
        if numbered:
            question = int(numbered[1])
            if question in answers:
                raise HTTPException(400, "Pregunta repetida en la clave.")
            answers[question] = numbered[2]
        elif re.fullmatch("[A-E]+", token):
            for letter in token:
                question = len(answers) + 1
                if question in answers:
                    raise HTTPException(400, "Pregunta repetida en la clave.")
                answers[question] = letter
        else:
            raise HTTPException(400, "Solo se admiten alternativas de A a E.")
    return answers


def exam_catalog():
    with auth.database() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT CodigoTipo AS code, Nombre AS name, ClaveRespuestas AS answers "
                       "FROM TipoExamen ORDER BY CodigoTipo")
        rows = cursor.fetchall()
    for row in rows:
        answers = row.pop("answers")
        row["configured"] = answers is not None
        row["key"] = decode_key(answers)
        row["count"] = len(row["key"])
    return rows


def decode_key(answers: str | None) -> dict[int, str]:
    return {question: answer for question, answer in enumerate(answers or "", 1) if answer in OPTIONS}


def exam_by_code(code: str):
    for exam in exam_catalog():
        if exam["code"] == code:
            return exam
    raise HTTPException(404, "Tipo de examen desconocido.")


def grade_sheet(sheet: Sheet, key: dict[int, str]) -> None:
    if not key:
        sheet.score = 0.0
        sheet.correct_count = 0
        sheet.incorrect_count = 0
        sheet.blank_count = len([a for a in sheet.answers if not a.answer or a.state == "blank"])
        return

    correct = 0
    incorrect = 0
    blank = 0
    points = 0.0

    for ans in sheet.answers:
        q = ans.question
        correct_ans = key.get(q, "").strip().upper()
        user_ans = (ans.answer or "").strip().upper()

        if not correct_ans:
            continue

        if not user_ans or ans.state == "blank":
            blank += 1
            # 0 puntos por respuesta en blanco
        elif ans.state in ("ok", "manual") and user_ans == correct_ans:
            correct += 1
            points += 1.0
        else:
            # Respuesta incorrecta o doble marca: -0.01 puntos
            incorrect += 1
            points -= 0.01

    sheet.correct_count = correct
    sheet.incorrect_count = incorrect
    sheet.blank_count = blank
    sheet.score = round(points, 4)


def sheet_payload(sheet: Sheet, with_answers: bool = False) -> dict:
    counts = {key: 0 for key in ("ok", "blank", "multiple", "uncertain", "manual")}
    for answer in sheet.answers:
        counts[answer.state] = counts.get(answer.state, 0) + 1
    counts["marked"] = counts["ok"] + counts["manual"]
    student_label = f"{sheet.student_code} - {sheet.student_name}".strip(" - ") if (sheet.student_code or sheet.student_name) else ""
    payload = {
        "id": sheet.id,
        "revision": sheet.revision,
        "source_name": sheet.source_name,
        "page_number": sheet.page_number,
        "student_id": sheet.student_id,
        "student_code": sheet.student_code,
        "student_name": sheet.student_name,
        "student": student_label,
        "status": sheet.status,
        "threshold": sheet.threshold,
        "score": sheet.score,
        "correct_count": sheet.correct_count,
        "incorrect_count": sheet.incorrect_count,
        "blank_count": sheet.blank_count,
        "counts": counts,
        "grid_calibration": sheet.grid_calibration,
        "image_url": f"/api/sheets/{sheet.id}/image",
        "source_image_url": f"/api/sheets/{sheet.id}/source-image",
    }
    if with_answers:
        payload["answers"] = [asdict(answer) for answer in sheet.answers]
    return payload


def encode(sheet):
    data = asdict(sheet)
    for field_name in ("source_path", "corrected_path", "revision", "position"):
        data.pop(field_name)
    return json.dumps(data, ensure_ascii=False, default=float)


def decode(row):
    data = json.loads(row["payload"])
    data["answers"] = [Answer(**a) for a in data["answers"]]
    return Sheet(
        **data,
        revision=row["revision"],
        position=row["position_no"],
    )


def load(batch_id=None, sheet_id=None, owner=None):
    with flow.transaction() as q:
        if sheet_id:
            row = q.one("SELECT LoteId AS batch,DatosLectura AS payload,Revision AS revision,Posicion AS position_no FROM HojaRespuesta WHERE HojaId=?", sheet_id)
            if not row:
                raise HTTPException(404, "Hoja no encontrada.")
            batch_id = row["batch"]
        b = q.one(flow.BATCH_QUERY + " WHERE b.LoteId=?", batch_id)
        if not b or (owner is not None and owner != b["teacher"]):
            raise HTTPException(404, "Lote no encontrado.")
        rows = (
            [row]
            if sheet_id
            else q.rows("SELECT DatosLectura AS payload,Revision AS revision,Posicion AS position_no FROM HojaRespuesta WHERE LoteId=? ORDER BY Posicion", batch_id)
        )
        return Batch(
            b["id"],
            b["teacher"],
            b["kind"],
            decode_key(b["answers"]),
            b["evaluation"],
            b["version"],
            b["title"],
            bool(b["active"]),
            [decode(r) for r in rows],
        )


def persist_upload(batch, files, user):
    start = len(batch.sheets)
    with tempfile.TemporaryDirectory(prefix="omr-") as directory:
        added = append_uploads(batch, files, Path(directory))
        with flow.transaction() as q:
            flow.check_batch(q, batch)
            if start == 0:
                q.run(
                    "INSERT INTO LoteExamen (LoteId,EvaluacionId,DocenteId,CodigoTipo,VersionClave,CreadoEn) VALUES(?,?,?,?,?,?)",
                    batch.id,
                    batch.evaluation,
                    batch.owner_id,
                    batch.exam_type,
                    batch.version,
                    flow.now(),
                )
            last = q.one(
                "SELECT COUNT(*) AS n, COALESCE(MAX(Posicion),0) AS pos FROM HojaRespuesta WHERE LoteId=?",
                batch.id,
            )
            if start != last["n"]:
                raise HTTPException(409, "Cambió el lote. Actualice la lista antes de continuar.")
            for pos, sheet in enumerate(batch.sheets[start:], last["pos"] + 1):
                sheet.position = pos
                flow.save_sheet(q, batch, sheet, encode(sheet), user, "Lectura")
                q.run("INSERT INTO ImagenHoja(HojaId,ImagenOriginal,ImagenCorregida) VALUES(?,?,?)",
                      sheet.id, sheet.source_path.read_bytes(), sheet.corrected_path.read_bytes())
                sheet.source_path = sheet.corrected_path = None
    return added


def edit(sheet_id, request, user, reopening=False):
    batch = load(sheet_id=sheet_id, owner=None if reopening else user["id"])
    sheet = batch.sheets[0]
    if request.revision != sheet.revision:
        raise HTTPException(409, "Otra sesión modificó la hoja. Vuelva a abrirla.")
    if (sheet.status == "approved") != reopening:
        raise HTTPException(
            409,
            "Solo el administrador puede reabrir una hoja aprobada."
            if not reopening
            else "La hoja no está aprobada.",
        )
    return batch, sheet


def save(batch, sheet, user, action, reason=""):
    with flow.transaction() as q:
        flow.check_batch(q, batch)
        flow.save_sheet(q, batch, sheet, encode(sheet), user, action, reason)
    return sheet_payload(sheet, True)


PDF_LOCK = Lock()


def page_images(upload: UploadFile, remaining: int):
    name = upload.filename or "sin nombre"
    suffix = Path(name).suffix.lower()
    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
    if suffix not in {*formats, ".pdf"}:
        raise HTTPException(400, f"{name}. Seleccione un PDF, JPG o PNG.")
    if remaining < 1:
        raise HTTPException(400, f"{name}. El lote supera las {MAX_SHEETS} hojas.")
    if not upload.file.read(1):
        raise HTTPException(400, f"{name}. El archivo está vacío.")
    upload.file.seek(0)
    if suffix != ".pdf":
        with Image.open(upload.file) as image:
            if image.format != formats[suffix]:
                raise HTTPException(400, f"{name}. El contenido no coincide con la extensión.")
            image.verify()
        upload.file.seek(0)
        data = np.frombuffer(upload.file.read(), dtype=np.uint8)
        page = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if page is None:
            raise HTTPException(400, f"{name}. Imagen dañada.")
        yield None, page
        return

    # MuPDF debe ejecutarse en un solo hilo a la vez.
    with PDF_LOCK, tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "document.pdf"
        with path.open("wb") as output:
            shutil.copyfileobj(upload.file, output)
        with pymupdf.open(path) as document:
            if not document.is_pdf or document.needs_pass or not document.page_count:
                raise HTTPException(400, f"{name}. Se requiere un PDF con páginas y sin contraseña.")
            if document.page_count > remaining:
                raise HTTPException(400, f"{name}. Quedan {remaining} hojas disponibles en el lote.")
            for index, page in enumerate(document, 1):
                scale = min(2, 4096 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
                yield index, cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)


def order_corners(points: np.ndarray) -> np.ndarray:
    ordered = np.zeros((4, 2), dtype=np.float32)
    sums = points.sum(axis=1)
    differences = np.diff(points, axis=1).reshape(-1)
    ordered[0] = points[np.argmin(sums)]
    ordered[2] = points[np.argmax(sums)]
    ordered[1] = points[np.argmin(differences)]
    ordered[3] = points[np.argmax(differences)]
    return ordered


def normalize_image(image: np.ndarray) -> np.ndarray:
    # Match the original HTML canvas model exactly: the complete image is
    # drawn into a fixed 1280 x 920 workspace before its grid is calibrated.
    return cv2.resize(image, (CANVAS_W, CANVAS_H), interpolation=cv2.INTER_LINEAR)


def calibrated_center(block: int, row: int, option: int, calibration: list[dict[str, float]] | None) -> tuple[float, float]:
    x, y = center(block, row, option)
    if not calibration:
        return x, y
    # Four corner bubbles per block allow a bilinear interpolation that keeps
    # the grid aligned even when the scan has local skew or perspective.
    top_left, top_right, bottom_left, bottom_right = calibration[block * 4:block * 4 + 4]
    horizontal = option / 4
    vertical = row / 34
    top_x = top_left["x"] + horizontal * (top_right["x"] - top_left["x"])
    top_y = top_left["y"] + horizontal * (top_right["y"] - top_left["y"])
    bottom_x = bottom_left["x"] + horizontal * (bottom_right["x"] - bottom_left["x"])
    bottom_y = bottom_left["y"] + horizontal * (bottom_right["y"] - bottom_left["y"])
    return (
        top_x + vertical * (bottom_x - top_x),
        top_y + vertical * (bottom_y - top_y),
    )


_RADIUS = 6.2
_R_INT = int(np.ceil(_RADIUS))
_YY, _XX = np.ogrid[-_R_INT:_R_INT+1, -_R_INT:_R_INT+1]
_CIRCLE_MASK = (_XX**2 + _YY**2) <= _RADIUS**2


def mean_ink(inv_gray: np.ndarray, cx: float, cy: float) -> float:
    """Cálculo vectorizado ultra rápido de tinta invertida sobre el parche circular."""
    x0, y0 = int(round(cx)), int(round(cy))
    y_min, y_max = max(0, y0 - _R_INT), min(CANVAS_H, y0 + _R_INT + 1)
    x_min, x_max = max(0, x0 - _R_INT), min(CANVAS_W, x0 + _R_INT + 1)
    patch = inv_gray[y_min:y_max, x_min:x_max]
    mask = _CIRCLE_MASK[y_min - (y0 - _R_INT):y_max - (y0 - _R_INT), x_min - (x0 - _R_INT):x_max - (x0 - _R_INT)]
    return float(patch[mask].mean()) if mask.any() else 0.0


def read_omr(image: np.ndarray, calibration: list[dict[str, float]] | None = None, threshold: int = 180) -> list[Answer]:
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image
    inv_gray = 255 - gray

    answers: list[Answer] = []
    for block in range(4):
        for row in range(35):
            question = block * 35 + row + 1
            scores = [mean_ink(inv_gray, *calibrated_center(block, row, option, calibration)) for option in range(5)]
            ranking = sorted(range(5), key=lambda index: scores[index], reverse=True)
            best, second = ranking[:2]
            contrast = scores[best] - scores[second]
            confidence = max(0.0, min(1.0, (scores[best] - threshold + contrast) / 100))
            marked_indices = [i for i in range(5) if scores[i] >= threshold]
            if len(marked_indices) >= 2 or (scores[best] >= threshold and scores[second] >= threshold - 8 and contrast < 20):
                marked_opts = sorted(set(marked_indices + [best, second])) if scores[second] >= threshold - 8 else sorted(marked_indices)
                value, state = "".join(OPTIONS[i] for i in marked_opts), "multiple"
            elif len(marked_indices) == 1 and contrast >= 20:
                value, state = OPTIONS[marked_indices[0]], "ok"
            elif scores[best] >= threshold:
                value, state = OPTIONS[best], "uncertain"
            else:
                value, state = "", "blank"
            answers.append(Answer(question, value, state, round(confidence, 2), dict(zip(OPTIONS, map(lambda n: round(n, 1), scores)))))
    return answers


def process_sheet(sheet: Sheet, key: dict[int, str]) -> None:
    source = cv2.imread(str(sheet.source_path), cv2.IMREAD_COLOR)
    if source is None:
        raise ValueError("No se pudo abrir la hoja")
    corrected = normalize_image(source)
    destination = sheet.source_path.with_suffix(".corrected.jpg")
    if not cv2.imwrite(str(destination), corrected):
        raise OSError("No se pudo guardar la imagen procesada")
    sheet.corrected_path = destination
    if not sheet.grid_calibration:
        sheet.grid_calibration = detect_grid(corrected)
    sheet.answers = read_omr(corrected, sheet.grid_calibration, sheet.threshold)
    grade_sheet(sheet, key)
    sheet.status = "review"


def append_uploads(batch: Batch, files: list[UploadFile], directory: Path):
    if not files:
        raise HTTPException(400, "Seleccione al menos un archivo.")
    with batch.upload_lock:
        pending = []
        for upload in files:
            name = upload.filename or "sin nombre"
            remaining = MAX_SHEETS - len(batch.sheets) - len(pending)
            try:
                for number, image in page_images(upload, remaining):
                    sheet_id = uuid.uuid4().hex
                    path = directory / f"{sheet_id}.jpg"
                    pending.append(Sheet(sheet_id, name, number, path))
                    if not cv2.imwrite(str(path), image):
                        raise HTTPException(507, f"{name}. No se pudo guardar la página.")
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(
                    400, f"{name}. No se pudo leer el archivo. Revise el formato y el contenido."
                ) from exc
        with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
            for sheet, future in [
                (item, pool.submit(process_sheet, item, batch.key)) for item in pending
            ]:
                try:
                    future.result()
                except Exception as exc:
                    raise HTTPException(400, f"No se pudo procesar {sheet.source_name}.") from exc
        batch.sheets.extend(pending)
        return len(pending)


def batch_payload(batch: Batch):
    return {
        "id": batch.id,
        "evaluation": batch.evaluation,
        "title": batch.title,
        "version": batch.version,
        "active": batch.active,
        "exam_type": batch.exam_type,
        "key": batch.key,
        "sheets": [sheet_payload(sheet) for sheet in batch.sheets],
    }


def require_teacher(request: Request, user=Depends(auth.current_user)):
    if user["role"] != "Docente":
        raise HTTPException(403, "Esta acción requiere una cuenta docente.")
    return user


teacher_api = APIRouter(dependencies=[Depends(require_teacher)])
app.include_router(flow.router)
app.include_router(flow.manager)
app.include_router(auth.router)
app.include_router(admin.router)


@teacher_api.get("/api/batches")
def my_batches(user=Depends(require_teacher)):
    return flow.batches(user["id"])


@teacher_api.post("/api/batches")
def create_batch(
    files: list[UploadFile] = File(...),
    exam_type: str = Form(...),
    evaluation: str = Form(...),
    user=Depends(require_teacher),
):
    with flow.transaction() as q:
        info = flow.evaluation(q, evaluation, False)
        key = flow.latest(q, evaluation, exam_type)
        if not info["active"] or not key:
            raise HTTPException(409, "Seleccione una evaluación activa con clave publicada.")
    if not flow.allowed_students(evaluation, exam_type, user["id"]):
        raise HTTPException(403, "No tiene estudiantes activos asignados para este tipo.")
    batch = Batch(
        uuid.uuid4().hex,
        user["id"],
        exam_type,
        decode_key(key["answers"]),
        evaluation,
        key["version"],
        info["title"],
    )
    persist_upload(batch, files, user)
    return batch_payload(batch)


@teacher_api.post("/api/batches/{batch_id}/sheets")
def add_sheets_to_batch(batch_id: str, files: list[UploadFile] = File(...), user=Depends(require_teacher)):
    batch = load(batch_id, owner=user["id"])
    if not batch.active:
        raise HTTPException(409, "Evaluación cerrada.")
    added = persist_upload(batch, files, user)
    return {**batch_payload(batch), "added": added}


@teacher_api.get("/api/batches/{batch_id}")
def get_batch(batch_id: str, user=Depends(require_teacher)):
    return batch_payload(load(batch_id, owner=user["id"]))


@app.get("/api/admin/summary", dependencies=[Depends(auth.administrator)])
def admin_summary():
    return admin.summary(flow.batches())


@app.get("/api/admin/report.xlsx", dependencies=[Depends(auth.administrator)])
def admin_report():
    return admin.report(flow.batches(), exam_catalog())


@teacher_api.get("/api/sheets/{sheet_id}")
def get_sheet(sheet_id: str, user=Depends(require_teacher)):
    batch = load(sheet_id=sheet_id, owner=user["id"])
    return {**sheet_payload(batch.sheets[0], True), "batch_id": batch.id}


@teacher_api.get("/api/sheets/{sheet_id}/image")
def get_image(sheet_id: str, user=Depends(require_teacher)):
    return image_response(sheet_id,user["id"])


@teacher_api.get("/api/sheets/{sheet_id}/source-image")
def get_source_image(sheet_id: str, user=Depends(require_teacher)):
    return image_response(sheet_id,user["id"],original=True)


def image_response(sheet_id, owner, original=False):
    column = "ImagenOriginal" if original else "ImagenCorregida"
    with flow.transaction() as q:
        image = q.one(
            f"SELECT i.{column} AS jpeg FROM ImagenHoja i JOIN HojaRespuesta s ON s.HojaId=i.HojaId "
            "WHERE i.HojaId=? AND s.DocenteId=?",
            sheet_id,
            owner,
        )
    if image is None:
        raise HTTPException(404, "Imagen no disponible.")
    return Response(
        content=image["jpeg"], media_type="image/jpeg", headers={"Cache-Control": "private, no-store"}
    )


@app.post("/api/admin/sheets/{sheet_id}/reopen", dependencies=[Depends(auth.administrator)])
def reopen(sheet_id: str, request: Reopening, user=Depends(auth.current_user)):
    if not request.reason.strip():
        raise HTTPException(400, "Indique el motivo de la reapertura.")
    batch, sheet = edit(sheet_id, request, user, True)
    sheet.status = "review"
    with flow.transaction() as q:
        flow.evaluation(q, batch.evaluation)
        # La revisión anterior permanece en HistorialHoja. Solo se retira el resultado vigente.
        if not q.run("DELETE FROM ExamenRevisado WHERE HojaId=?", sheet.id):
            raise HTTPException(409, "La hoja ya no tiene una aprobación vigente.")
        if request.target_version and request.target_version != batch.version:
            key = flow.latest(q, batch.evaluation, batch.exam_type)
            if request.target_version != key["version"]:
                raise HTTPException(409, "La clave publicada cambió. Actualice antes de reabrir.")
            # Un lote siempre se exporta con una sola clave. Conservar intactas las demás hojas.
            batch.id = uuid.uuid4().hex
            batch.version = key["version"]
            batch.key = decode_key(key["answers"])
            grade_sheet(sheet, batch.key)
            q.run(
                "INSERT INTO LoteExamen (LoteId,EvaluacionId,DocenteId,CodigoTipo,VersionClave,CreadoEn) VALUES(?,?,?,?,?,?)",
                batch.id,
                batch.evaluation,
                batch.owner_id,
                batch.exam_type,
                batch.version,
                flow.now(),
            )
            q.run(
                "UPDATE HojaRespuesta SET LoteId=?,Posicion=1 WHERE HojaId=? AND Revision=?",
                batch.id,
                sheet.id,
                sheet.revision,
            )
        flow.save_sheet(q, batch, sheet, encode(sheet), user, "Reapertura", request.reason.strip())
    return sheet_payload(sheet, True)


@teacher_api.post("/api/sheets/{sheet_id}/read")
def reread_sheet(sheet_id: str, request: ReadRequest, user=Depends(require_teacher)):
    if not request.confirmed:
        raise HTTPException(409, "Confirme la sustitución de las correcciones manuales.")
    batch, sheet = edit(sheet_id, request, user)
    jpeg = image_response(sheet_id, user["id"]).body
    corrected = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if corrected is None:
        raise HTTPException(404, "No se encontró la imagen procesada.")
    sheet.threshold = request.threshold
    sheet.answers = read_omr(corrected, sheet.grid_calibration, sheet.threshold)
    grade_sheet(sheet, batch.key)
    sheet.status = "review"
    return save(batch, sheet, user, "Relectura", "Sustitución confirmada, umbral " + str(request.threshold))


@teacher_api.post("/api/sheets/{sheet_id}/answers")
def update_answers(sheet_id: str, request: AnswersUpdateRequest, user=Depends(require_teacher)):
    if not request.reason.strip() or [a.question for a in request.answers] != list(range(1, 141)):
        raise HTTPException(400, "Indique el motivo y envíe las preguntas 1 a 140 en orden.")
    batch, sheet = edit(sheet_id, request, user)
    scores_map = {ans.question: ans.scores for ans in sheet.answers}
    old_answers_map = {ans.question: ans.answer for ans in sheet.answers}
    new_answers: list[Answer] = []
    for item in request.answers:
        val = item.answer.strip().upper() if item.answer else ""
        old_val = old_answers_map.get(item.question, "")
        original = sheet.answers[item.question - 1]
        if val == old_val and item.state == original.state:
            new_answers.append(original)
            continue
        if val not in ("", "DOBLE", "MULTIPLE", *OPTIONS) and val != old_val:
            raise HTTPException(400, "Alternativa inválida.")
        if item.state not in ("ok", "manual", "uncertain", "multiple", "blank"):
            raise HTTPException(400, "Estado inválido.")
        if val in ("MULTIPLE", "DOBLE") or len(val) > 1 or item.state == "multiple":
            state = "multiple"
            val = val if (val in ("MULTIPLE", "DOBLE") or len(val) > 1) else "DOBLE"
            confidence = 1.0
        elif not val:
            state = "blank"
            confidence = 1.0 if val != old_val else item.confidence
        elif val != old_val or item.state == "manual":
            state = "manual"
            confidence = 1.0
        else:
            state = item.state if val else "blank"
            confidence = item.confidence
        new_answers.append(
            Answer(
                question=item.question,
                answer=val,
                state=state,
                confidence=confidence,
                scores=scores_map.get(item.question, {}),
            )
        )
    sheet.answers = new_answers
    grade_sheet(sheet, batch.key)
    sheet.status = "review"
    return save(batch, sheet, user, "Corrección", request.reason.strip())


@teacher_api.post("/api/sheets/{sheet_id}/approve")
def approve_sheet(sheet_id: str, request: Review, user=Depends(require_teacher)):
    batch, sheet = edit(sheet_id, request, user)
    if not sheet.student_id or not any(
        s["id"] == sheet.student_id
        for s in flow.allowed_students(batch.evaluation, batch.exam_type, user["id"])
    ):
        raise HTTPException(400, "No se puede aprobar la hoja porque no tiene un estudiante asignado")
    if not request.confirmed and (
        not sheet.grid_calibration or any(a.state in ("uncertain", "multiple") for a in sheet.answers)
    ):
        raise HTTPException(409, "Revise la calibración y las marcas dudosas antes de aprobar.")
    if len(sheet.answers) != 140:
        raise HTTPException(400, "La hoja no tiene una lectura completa")
    grade_sheet(sheet, batch.key)
    sheet.status = "approved"
    return save(
        batch, sheet, user, "Aprobación", "Revisión de incidencias confirmada" if request.confirmed else ""
    )


@app.get("/api/exam-types")
def get_exam_types(user=Depends(auth.current_user)):
    exams = exam_catalog()
    for exam in exams:
        if user["role"] != "Administrador":
            exam.pop("key")
        else:
            with flow.transaction() as q:
                drafts = q.rows(
                    "SELECT Origen AS origin,Respuestas AS answers FROM BorradorClave WHERE CodigoTipo=? ORDER BY JSON_LENGTH(Respuestas) DESC",
                    exam["code"],
                )
            if drafts:
                exam["drafts"] = [{"origin": d["origin"], "key": json.loads(d["answers"])} for d in drafts]
                exam["draft"] = exam["drafts"][0]["key"]
    return exams


@app.get("/api/answer-key", dependencies=[Depends(auth.administrator)])
def get_answer_key(code: str = "T01"):
    return exam_by_code(code)


@app.post("/api/answer-key", dependencies=[Depends(auth.administrator)])
def set_answer_key(request: AnswerKeyRequest):
    name = request.name.strip() if request.name is not None else None
    if name == "":
        raise HTTPException(400, "Escriba un nombre de examen.")
    key = request.key
    if request.key_text is not None:
        key = parse_key_text(request.key_text)
    answers = None
    if key is not None:
        key = {q: value.strip().upper() for q, value in key.items()}
        if any(q < 1 or q > 140 or v not in OPTIONS for q, v in key.items()):
            raise HTTPException(400, "Use números de pregunta del 1 al 140 y alternativas de A a E.")
        answers = "".join(key.get(q, "-") for q in range(1, max(key, default=0) + 1))
    elif name is None:
        raise HTTPException(400, "Falta el nombre o la clave.")
    with auth.database() as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE TipoExamen SET Nombre=COALESCE(%s,Nombre), "
            "ClaveRespuestas=COALESCE(%s,ClaveRespuestas) WHERE CodigoTipo=%s",
            (name, answers, request.code),
        )
        connection.commit()
    return exam_by_code(request.code)


@app.get("/api/students", dependencies=[Depends(auth.current_user)])
def get_students(evaluation: str="", kind: str="",user=Depends(auth.current_user)):
    if user["role"]=="Administrador":
        return roster.get_roster()
    return {"students":flow.allowed_students(evaluation,kind,user["id"])}


@app.post("/api/students", dependencies=[Depends(auth.administrator)])
def update_students(request: roster.StudentsUpdateRequest):
    return roster.save_roster(request)


@teacher_api.post("/api/sheets/{sheet_id}/student")
def assign_student(sheet_id: str, request: AssignStudentRequest,user=Depends(require_teacher)):
    batch, sheet = edit(sheet_id,request,user)
    selected = None
    query = (request.code or request.student or request.name).strip().casefold()
    if request.student_id is not None or query:
        students = flow.allowed_students(batch.evaluation,batch.exam_type,user["id"])
        if request.student_id is not None:
            matches = [s for s in students if s["id"] == request.student_id]
        else:
            matches = [s for s in students if query in
                       (s["code"].casefold(), s["dni"], s["name"].casefold(), s["label"].casefold())]
        if len(matches) != 1:
            raise HTTPException(400, "Seleccione un alumno del padrón por código o DNI.")
        selected = matches[0]
    student_id = selected["id"] if selected else None
    sheet.student_id = student_id
    sheet.student_code = (selected["code"] or selected["dni"]) if selected else ""
    sheet.student_name = selected["name"] if selected else ""
    return save(batch,sheet,user,"Vinculación")


def build_excel_file(batch: Batch, is_detailed_view: bool = False) -> io.BytesIO:
    approved = [sheet for sheet in batch.sheets if sheet.status == "approved"]
    if not approved:
        raise HTTPException(400, "Apruebe al menos una hoja antes de exportar")
    key = batch.key

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    font_header = Font(bold=True, color="FFFFFF", size=11)
    font_bold = Font(bold=True, size=10)
    font_gray = Font(size=10, color="8A99AD")
    font_correct = Font(bold=True, size=10, color="0D6130")
    font_incorrect = Font(bold=True, size=10, color="B52A10")

    fill_header_navy = PatternFill(start_color="1D3C6E", end_color="1D3C6E", fill_type="solid")
    fill_header_blue = PatternFill(start_color="2B579A", end_color="2B579A", fill_type="solid")
    fill_clave = PatternFill(start_color="FFF3CD", end_color="FFF3CD", fill_type="solid")
    fill_clave_q = PatternFill(start_color="D9E8FB", end_color="D9E8FB", fill_type="solid")
    fill_correct = PatternFill(start_color="D9F2E6", end_color="D9F2E6", fill_type="solid")
    fill_incorrect = PatternFill(start_color="FCE4EC", end_color="FCE4EC", fill_type="solid")
    fill_blank = PatternFill(start_color="F8F9FA", end_color="F8F9FA", fill_type="solid")
    fill_even_row = PatternFill(start_color="F7F9FC", end_color="F7F9FC", fill_type="solid")

    thin_border = Border(
        left=Side(style="thin", color="DCE4EE"),
        right=Side(style="thin", color="DCE4EE"),
        top=Side(style="thin", color="DCE4EE"),
        bottom=Side(style="thin", color="DCE4EE"),
    )
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")
    align_header = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # ================== HOJA: Respuestas Marcadas (P1-P140) ==================
    ws_matriz = wb.active
    ws_matriz.title = "Respuestas Marcadas (P1-P140)"

    matriz_headers = ["N°", "Código", "Estudiante", "Nota Final", "Aciertos", "Errores", "En Blanco"]
    for q in range(1, 141):
        matriz_headers.append(f"P{q}")

    ws_matriz.append(matriz_headers)
    for col_idx in range(1, len(matriz_headers) + 1):
        cell = ws_matriz.cell(row=1, column=col_idx)
        cell.font = font_header
        cell.fill = fill_header_navy if col_idx <= 7 else fill_header_blue
        cell.alignment = align_header
        cell.border = thin_border

    # Fila 2: Clave Oficial
    row_clave = ["", "", "CLAVE OFICIAL", "", len(key), "", ""]
    for q in range(1, 141):
        row_clave.append(key.get(q, "-").strip().upper() or "-")
    ws_matriz.append(row_clave)
    for col_idx in range(1, len(row_clave) + 1):
        cell = ws_matriz.cell(row=2, column=col_idx)
        cell.border = thin_border
        cell.alignment = align_center
        cell.font = font_bold
        if col_idx == 3:
            cell.alignment = align_left
            cell.fill = fill_clave
        elif col_idx > 7:
            cell.fill = fill_clave_q

    student_start_row = 3
    correct_counts_per_q = {q: 0 for q in range(1, 141)}

    for idx, sheet in enumerate(approved, 1):
        student_display = f"{sheet.student_code} - {sheet.student_name}".strip(" - ") if (sheet.student_code or sheet.student_name) else ""
        row_student = [
            idx,
            sheet.student_code,
            sheet.student_name or student_display,
            round(sheet.score, 4),
            sheet.correct_count,
            sheet.incorrect_count,
            sheet.blank_count,
        ]

        ans_map = {a.question: a for a in sheet.answers}
        for q in range(1, 141):
            ans = ans_map.get(q)
            user_ans = (ans.answer if ans else "") or ""
            row_student.append(user_ans if user_ans else "-")

        ws_matriz.append(row_student)
        curr_row = student_start_row + idx - 1
        is_even = (idx % 2 == 0)

        for col_idx in range(1, 8):
            cell = ws_matriz.cell(row=curr_row, column=col_idx)
            cell.border = thin_border
            cell.alignment = align_left if col_idx == 3 else align_center
            if is_even:
                cell.fill = fill_even_row

        score_cell = ws_matriz.cell(row=curr_row, column=4)
        score_cell.number_format = '0.00'
        score_cell.font = font_bold

        for q in range(1, 141):
            col_idx = 7 + q
            cell = ws_matriz.cell(row=curr_row, column=col_idx)
            cell.border = thin_border
            cell.alignment = align_center

            ans = ans_map.get(q)
            user_ans = (ans.answer if ans else "").strip().upper() if ans else ""
            correct_ans = key.get(q, "").strip().upper()

            if not user_ans or (ans and ans.state == "blank"):
                cell.value = "-"
                cell.fill = fill_blank
                cell.font = font_gray
            elif not correct_ans:
                cell.value = user_ans
                cell.font = font_gray
            elif user_ans == "DOBLE" or (ans and ans.state == "multiple") or len(user_ans) > 1:
                cell.value = user_ans
                cell.fill = fill_incorrect
                cell.font = font_incorrect
            elif correct_ans and user_ans == correct_ans:
                cell.value = user_ans
                cell.fill = fill_correct
                cell.font = font_correct
                correct_counts_per_q[q] += 1
            else:
                cell.value = user_ans
                cell.fill = fill_incorrect
                cell.font = font_incorrect

    # Filas estadísticas
    total_students = len(approved)
    stat_row_aciertos = ["", "", "TOTAL ACIERTOS", "", "", "", ""]
    stat_row_porcentaje = ["", "", "% ÉXITO", "", "", "", ""]
    for q in range(1, 141):
        c = correct_counts_per_q[q]
        stat_row_aciertos.append(c)
        pct = (c / total_students) if total_students > 0 else 0.0
        stat_row_porcentaje.append(round(pct * 100, 1))

    ws_matriz.append(stat_row_aciertos)
    row_aciertos_num = student_start_row + total_students
    for col_idx in range(1, len(stat_row_aciertos) + 1):
        cell = ws_matriz.cell(row=row_aciertos_num, column=col_idx)
        cell.border = thin_border
        cell.alignment = align_left if col_idx == 3 else align_center
        cell.font = font_bold
        if col_idx == 3 or col_idx > 7:
            cell.fill = fill_clave_q

    ws_matriz.append(stat_row_porcentaje)
    row_pct_num = row_aciertos_num + 1
    for col_idx in range(1, len(stat_row_porcentaje) + 1):
        cell = ws_matriz.cell(row=row_pct_num, column=col_idx)
        cell.border = thin_border
        cell.alignment = align_left if col_idx == 3 else align_center
        cell.font = font_bold
        if col_idx > 7:
            cell.number_format = '0.0"%"'
            cell.fill = fill_clave

    ws_matriz.column_dimensions["A"].width = 6
    ws_matriz.column_dimensions["B"].width = 15
    ws_matriz.column_dimensions["C"].width = 34
    ws_matriz.column_dimensions["D"].width = 12
    ws_matriz.column_dimensions["E"].width = 10
    ws_matriz.column_dimensions["F"].width = 10
    ws_matriz.column_dimensions["G"].width = 10
    for q in range(1, 141):
        ws_matriz.column_dimensions[get_column_letter(7 + q)].width = 5.2

    ws_matriz.freeze_panes = "H3"

    # ================== HOJA: Resumen ==================
    ws_resumen = wb.create_sheet(title="Resumen")
    resumen_headers = [
        "N°", "Código", "Estudiante", "Correctas", "Incorrectas",
        "En Blanco", "Nota Final", "Estado de revisión"
    ]
    ws_resumen.append(resumen_headers)
    for col_idx, _ in enumerate(resumen_headers, 1):
        cell = ws_resumen.cell(row=1, column=col_idx)
        cell.font = font_header
        cell.fill = fill_header_blue
        cell.alignment = align_header
        cell.border = thin_border

    for idx, sheet in enumerate(approved, 1):
        student_display = f"{sheet.student_code} - {sheet.student_name}".strip(" - ") if (sheet.student_code or sheet.student_name) else ""
        row_data = [
            idx,
            sheet.student_code,
            sheet.student_name or student_display,
            sheet.correct_count,
            sheet.incorrect_count,
            sheet.blank_count,
            round(sheet.score, 4),
            "Revisión aprobada",
        ]
        ws_resumen.append(row_data)
        row_num = idx + 1
        for col_idx in range(1, len(row_data) + 1):
            cell = ws_resumen.cell(row=row_num, column=col_idx)
            cell.border = thin_border
            cell.alignment = align_left if col_idx == 3 else align_center
            if idx % 2 == 0:
                cell.fill = fill_even_row
        nota_cell = ws_resumen.cell(row=row_num, column=7)
        nota_cell.number_format = '0.00'
        estado_cell = ws_resumen.cell(row=row_num, column=8)
        nota_cell.font = font_bold
        estado_cell.fill = fill_correct
        estado_cell.font = font_correct

    for col_idx, header in enumerate(resumen_headers, 1):
        max_len = len(header)
        for row in ws_resumen.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx):
            for cell in row:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
        ws_resumen.column_dimensions[ws_resumen.cell(row=1, column=col_idx).column_letter].width = min(max_len + 4, 40)

    # ================== HOJA: Detalle por Pregunta ==================
    ws_detalle = wb.create_sheet(title="Detalle por Pregunta")
    detalle_headers = [
        "Archivo", "Página", "Código Estudiante", "Estudiante",
        "Pregunta", "Clave", "Respuesta", "Resultado", "Puntos",
        "Nota Examen", "Estado", "Confianza"
    ]
    ws_detalle.append(detalle_headers)
    for col_idx, _ in enumerate(detalle_headers, 1):
        cell = ws_detalle.cell(row=1, column=col_idx)
        cell.font = font_header
        cell.fill = fill_header_blue
        cell.alignment = align_header
        cell.border = thin_border

    detail_row_num = 2
    for sheet in approved:
        student_display = f"{sheet.student_code} - {sheet.student_name}".strip(" - ") if (sheet.student_code or sheet.student_name) else ""
        for answer in sheet.answers:
            q = answer.question
            correct_ans = key.get(q, "").strip().upper()
            user_ans = (answer.answer or "").strip().upper()
            if not correct_ans:
                res = "SIN_CLAVE"
                pts = 0.0
            elif not user_ans or answer.state == "blank":
                res = "BLANCO"
                pts = 0.0
            elif answer.state in ("ok", "manual") and user_ans == correct_ans:
                res = "CORRECTA"
                pts = 1.0
            else:
                res = "INCORRECTA"
                pts = -0.01
            row_data = [
                sheet.source_name,
                sheet.page_number or "",
                sheet.student_code,
                sheet.student_name or student_display,
                q,
                correct_ans,
                user_ans,
                res,
                pts,
                round(sheet.score, 4),
                answer.state,
                answer.confidence,
            ]
            ws_detalle.append(row_data)
            for col_idx in range(1, len(row_data) + 1):
                cell = ws_detalle.cell(row=detail_row_num, column=col_idx)
                cell.border = thin_border
                cell.alignment = align_center
            res_cell = ws_detalle.cell(row=detail_row_num, column=8)
            if res == "CORRECTA":
                res_cell.fill = fill_correct
                res_cell.font = font_correct
            elif res == "INCORRECTA":
                res_cell.fill = fill_incorrect
                res_cell.font = font_incorrect
            detail_row_num += 1

    for col_idx, header in enumerate(detalle_headers, 1):
        max_len = len(header)
        for row in ws_detalle.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx):
            for cell in row:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
        ws_detalle.column_dimensions[ws_detalle.cell(row=1, column=col_idx).column_letter].width = min(max_len + 4, 40)

    if is_detailed_view:
        wb.active = ws_matriz
        wb._sheets = [ws_matriz, ws_resumen, ws_detalle]
    else:
        wb.active = ws_resumen
        wb._sheets = [ws_resumen, ws_matriz, ws_detalle]

    output = io.BytesIO()
    meta = wb.create_sheet("Identificación")
    for label,value in [("Evaluación",batch.title),("Tipo",batch.exam_type),("Versión de clave",batch.version),
                        ("Docente",batch.owner_id),("Lote",batch.id)]:
        meta.append([label,value])
    meta.column_dimensions["A"].width = 24
    meta.column_dimensions["B"].width = 46
    for page in wb:
        for row in page:
            for cell in row:
                if cell.data_type=="f":
                    cell.data_type="s"
    wb.save(output)
    output.seek(0)
    return output


@teacher_api.get("/api/batches/{batch_id}/export.xlsx")
def export_xlsx(batch_id: str,user=Depends(require_teacher)):
    batch = load(batch_id,owner=user["id"])
    output = build_excel_file(batch, is_detailed_view=False)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=resultados-omr.xlsx"},
    )


@teacher_api.get("/api/batches/{batch_id}/export-detailed.xlsx")
def export_detailed_xlsx(batch_id: str,user=Depends(require_teacher)):
    batch = load(batch_id,owner=user["id"])
    output = build_excel_file(batch, is_detailed_view=True)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=respuestas-detalladas-omr.xlsx"},
    )


@teacher_api.get("/api/batches/{batch_id}/results")
def get_batch_results(batch_id: str,user=Depends(require_teacher)):
    batch = load(batch_id,owner=user["id"])
    approved = [sheet for sheet in batch.sheets if sheet.status == "approved"]
    results = []
    for idx, sheet in enumerate(approved, 1):
        student_display = f"{sheet.student_code} - {sheet.student_name}".strip(" - ") if (sheet.student_code or sheet.student_name) else ""
        results.append({
            "number": idx,
            "sheet_id": sheet.id,
            "student_code": sheet.student_code,
            "student_name": sheet.student_name,
            "student": student_display,
            "correct_count": sheet.correct_count,
            "incorrect_count": sheet.incorrect_count,
            "blank_count": sheet.blank_count,
            "score": round(sheet.score, 4),
            "source_name": sheet.source_name,
            "page_number": sheet.page_number,
        })
    return {"results": results, "total": len(results)}


app.include_router(teacher_api)
@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
def index():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    def version_asset(match: re.Match[str]) -> str:
        filename = match["filename"]
        version = sha256((STATIC_DIR / filename).read_bytes()).hexdigest()[:16]
        return f'{match["attribute"]}="/{filename}?v={version}"'

    html = re.sub(r'(?P<attribute>src|href)="/(?P<filename>[\w.-]+\.(?:js|css))"', version_asset, html)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=STATIC_DIR), name="static")

