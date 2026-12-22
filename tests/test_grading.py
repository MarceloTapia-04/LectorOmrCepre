"""Coincidencia entre la calificación y las tres pestañas del docente."""

from openpyxl import load_workbook

from app.batch_report import build_excel_file
from app.main import Answer, Batch, Sheet, grade_sheet


def test_uncertain_manual_and_unkeyed_answers():
    key = {i: "A" for i in range(1, 7)}
    sheet = Sheet(
        "id",
        "prueba.pdf",
        1,
        status="approved",
        answers=[
            Answer(1, "A", "uncertain"),
            Answer(2, "AB", "multiple"),
            Answer(3, "A", "ok"),
            Answer(4, "A", "manual"),
            Answer(5),
            Answer(6, "B", "ok"),
            Answer(7, "A", "ok"),
            Answer(8),
        ],
    )
    grade_sheet(sheet, key)
    assert (sheet.score, sheet.correct_count, sheet.incorrect_count, sheet.blank_count) == (1.97, 2, 3, 1)
    batch = Batch("lote", 2, "T01", key, "evaluacion", 1, "Prueba", sheets=[sheet])
    book = load_workbook(build_excel_file(batch))
    matrix = book["Respuestas Marcadas (P1-P140)"]
    detail = book["Detalle por Pregunta"]
    assert book["Resumen"]["G2"].value == matrix["D3"].value == 1.97
    assert [cell.value for cell in matrix[4][7:15]] == [0, 0, 1, 1, 0, 0, 0, 0]
    assert [cell.value for cell in matrix[5][7:15]] == [0, 0, 100, 100, 0, 0, 0, 0]
    assert matrix["H3"].fill.fgColor.rgb == matrix["I3"].fill.fgColor.rgb != matrix["J3"].fill.fgColor.rgb
    assert list(detail.iter_rows(min_row=2, min_col=8, max_col=9, values_only=True)) == [
        ("INCORRECTA", -0.01),
        ("INCORRECTA", -0.01),
        ("CORRECTA", 1),
        ("CORRECTA", 1),
        ("BLANCO", 0),
        ("INCORRECTA", -0.01),
        ("SIN_CLAVE", 0),
        ("SIN_CLAVE", 0),
    ]
    grade_sheet(sheet, {})
    assert (sheet.score, sheet.correct_count, sheet.incorrect_count, sheet.blank_count) == (0, 0, 0, 0)
