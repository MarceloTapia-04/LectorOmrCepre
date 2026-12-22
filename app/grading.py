"""Regla común para la nota, la matriz de aciertos y el detalle de Excel."""


def grade_answer(answer, correct: str) -> tuple[str, float]:
    correct = correct.strip().upper()
    if not correct:
        return "SIN_CLAVE", 0.0
    if answer is None or answer.state == "blank" or not (answer.answer or "").strip():
        return "BLANCO", 0.0
    if answer.state in ("ok", "manual") and answer.answer.strip().upper() == correct:
        return "CORRECTA", 1.0
    return "INCORRECTA", -0.01
