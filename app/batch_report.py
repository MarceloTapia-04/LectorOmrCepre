"""Libros de Excel con las hojas aprobadas de un lote."""

from io import BytesIO

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


_QUESTIONS = range(1, 141)
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
_BOLD = Font(bold=True, size=10)
_GRAY = Font(size=10, color="8A99AD")
_CORRECT = Font(bold=True, size=10, color="0D6130")
_INCORRECT = Font(bold=True, size=10, color="B52A10")
_HEADER_NAVY = PatternFill("solid", fgColor="1D3C6E", bgColor="1D3C6E")
_HEADER_BLUE = PatternFill("solid", fgColor="2B579A", bgColor="2B579A")
_KEY_LABEL = PatternFill("solid", fgColor="FFF3CD", bgColor="FFF3CD")
_KEY_ANSWER = PatternFill("solid", fgColor="D9E8FB", bgColor="D9E8FB")
_CORRECT_FILL = PatternFill("solid", fgColor="D9F2E6", bgColor="D9F2E6")
_INCORRECT_FILL = PatternFill("solid", fgColor="FCE4EC", bgColor="FCE4EC")
_BLANK_FILL = PatternFill("solid", fgColor="F8F9FA", bgColor="F8F9FA")
_EVEN_ROW = PatternFill("solid", fgColor="F7F9FC", bgColor="F7F9FC")
_BORDER_SIDE = Side(style="thin", color="DCE4EE")
_BORDER = Border(left=_BORDER_SIDE, right=_BORDER_SIDE, top=_BORDER_SIDE, bottom=_BORDER_SIDE)
_CENTER = Alignment(horizontal="center", vertical="center")
_LEFT = Alignment(horizontal="left", vertical="center")
_HEADER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _write_header(page, labels, *, navy_columns=0):
    page.append(labels)
    for cell in page[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_NAVY if cell.column <= navy_columns else _HEADER_BLUE
        cell.alignment = _HEADER
        cell.border = _BORDER


def _write_row(page, row, values, *, left_column=None, striped=False):
    for column, value in enumerate(values, 1):
        cell = page.cell(row, column, value)
        cell.border = _BORDER
        cell.alignment = _LEFT if column == left_column else _CENTER
        if striped:
            cell.fill = _EVEN_ROW


def _fit_columns(page):
    for column in page.columns:
        width = max(len(str(cell.value)) for cell in column if cell.value is not None)
        page.column_dimensions[column[0].column_letter].width = min(width + 4, 40)


def _student_name(sheet):
    return sheet.student_name or sheet.student_code.strip(" - ")


def _write_matrix(page, approved, key):
    page.title = "Respuestas Marcadas (P1-P140)"
    labels = ["N°", "Código", "Estudiante", "Nota Final", "Aciertos", "Errores", "En Blanco"]
    question_column_offset = len(labels)
    _write_header(page, labels + [f"P{question}" for question in _QUESTIONS], navy_columns=question_column_offset)

    key_answers = {question: key.get(question, "").strip().upper() for question in _QUESTIONS}
    _write_row(
        page,
        2,
        ["", "", "CLAVE OFICIAL", "", len(key), "", ""] + [answer or "-" for answer in key_answers.values()],
        left_column=3,
    )
    for cell in page[2]:
        cell.font = _BOLD
        if cell.column == 3:
            cell.fill = _KEY_LABEL
        elif cell.column > question_column_offset:
            cell.fill = _KEY_ANSWER

    correct_counts = dict.fromkeys(_QUESTIONS, 0)
    for index, sheet in enumerate(approved, 1):
        row = index + 2
        _write_row(
            page,
            row,
            [index, sheet.student_code, _student_name(sheet), round(sheet.score, 4),
             sheet.correct_count, sheet.incorrect_count, sheet.blank_count],
            left_column=3,
            striped=index % 2 == 0,
        )
        score = page.cell(row, 4)
        score.number_format = "0.00"
        score.font = _BOLD

        answers = {answer.question: answer for answer in sheet.answers}
        for question, correct in key_answers.items():
            cell = page.cell(row, question_column_offset + question)
            cell.border = _BORDER
            cell.alignment = _CENTER
            answer = answers.get(question)
            marked = (answer.answer or "").strip().upper() if answer else ""
            if not marked or answer.state == "blank":
                cell.value = "-"
                cell.fill = _BLANK_FILL
                cell.font = _GRAY
                continue

            cell.value = marked
            if not correct:
                cell.font = _GRAY
            elif answer.state != "multiple" and marked == correct and len(marked) == 1:
                cell.fill = _CORRECT_FILL
                cell.font = _CORRECT
                correct_counts[question] += 1
            else:
                cell.fill = _INCORRECT_FILL
                cell.font = _INCORRECT

    counts = list(correct_counts.values())
    totals_row = len(approved) + 3
    _write_row(page, totals_row, ["", "", "TOTAL ACIERTOS", "", "", "", ""] + counts, left_column=3)
    for cell in page[totals_row]:
        cell.font = _BOLD
        if cell.column == 3 or cell.column > question_column_offset:
            cell.fill = _KEY_ANSWER

    percentages = [round(count / len(approved) * 100, 1) for count in counts]
    percent_row = totals_row + 1
    _write_row(page, percent_row, ["", "", "% ÉXITO", "", "", "", ""] + percentages, left_column=3)
    for cell in page[percent_row]:
        cell.font = _BOLD
        if cell.column > question_column_offset:
            cell.number_format = '0.0"%"'
            cell.fill = _KEY_LABEL

    for column, width in enumerate((6, 15, 34, 12, 10, 10, 10), 1):
        page.column_dimensions[get_column_letter(column)].width = width
    for question in _QUESTIONS:
        page.column_dimensions[get_column_letter(question_column_offset + question)].width = 5.2
    page.freeze_panes = "H3"


def _write_summary(page, approved):
    _write_header(page, [
        "N°", "Código", "Estudiante", "Correctas", "Incorrectas",
        "En Blanco", "Nota Final", "Estado de revisión",
    ])
    for index, sheet in enumerate(approved, 1):
        row = index + 1
        _write_row(
            page,
            row,
            [index, sheet.student_code, _student_name(sheet), sheet.correct_count, sheet.incorrect_count,
             sheet.blank_count, round(sheet.score, 4), "Revisión aprobada"],
            left_column=3,
            striped=index % 2 == 0,
        )
        score = page.cell(row, 7)
        score.number_format = "0.00"
        score.font = _BOLD
        status = page.cell(row, 8)
        status.fill = _CORRECT_FILL
        status.font = _CORRECT
    _fit_columns(page)


def _write_details(page, approved, key):
    _write_header(page, [
        "Archivo", "Página", "Código Estudiante", "Estudiante",
        "Pregunta", "Clave", "Respuesta", "Resultado", "Puntos",
        "Nota Examen", "Estado", "Confianza",
    ])
    row = 2
    for sheet in approved:
        for answer in sheet.answers:
            correct = key.get(answer.question, "").strip().upper()
            marked = (answer.answer or "").strip().upper()
            if not correct:
                result, points = "SIN_CLAVE", 0.0
            elif not marked or answer.state == "blank":
                result, points = "BLANCO", 0.0
            elif answer.state in ("ok", "manual") and marked == correct:
                result, points = "CORRECTA", 1.0
            else:
                result, points = "INCORRECTA", -0.01
            _write_row(page, row, [
                sheet.source_name, sheet.page_number or "", sheet.student_code, _student_name(sheet),
                answer.question, correct, marked, result, points,
                round(sheet.score, 4), answer.state, answer.confidence,
            ])
            result_cell = page.cell(row, 8)
            if result == "CORRECTA":
                result_cell.fill = _CORRECT_FILL
                result_cell.font = _CORRECT
            elif result == "INCORRECTA":
                result_cell.fill = _INCORRECT_FILL
                result_cell.font = _INCORRECT
            row += 1
    _fit_columns(page)


def build_excel_file(batch, is_detailed_view: bool = False) -> BytesIO:
    approved = [sheet for sheet in batch.sheets if sheet.status == "approved"]
    if not approved:
        raise HTTPException(400, "Apruebe al menos una hoja antes de exportar")

    workbook = Workbook()
    matrix = workbook.active
    _write_matrix(matrix, approved, batch.key)
    summary = workbook.create_sheet("Resumen")
    _write_summary(summary, approved)
    _write_details(workbook.create_sheet("Detalle por Pregunta"), approved, batch.key)
    if not is_detailed_view:
        workbook.move_sheet(summary, offset=-1)
    workbook.active = matrix

    metadata = workbook.create_sheet("Identificación")
    for label, value in (
        ("Evaluación", batch.title),
        ("Tipo", batch.exam_type),
        ("Versión de clave", batch.version),
        ("Docente", batch.owner_id),
        ("Lote", batch.id),
    ):
        metadata.append([label, value])
    metadata.column_dimensions["A"].width = 24
    metadata.column_dimensions["B"].width = 46

    # Conserva como texto los valores del padrón que empiezan con "=".
    for page in workbook:
        for row in page:
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
