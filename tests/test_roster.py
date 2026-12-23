def test_preview_and_confirm(setup):
    client, user = setup
    url = "/api/students"
    initial = client.get(url).json()
    payload = {
        "version": initial["version"],
        "students_text": "80000001;Uno editado\n01234567\tTres\tDerecho",
    }
    preview = client.post(url + "/preview", json=payload).json()
    assert not preview["errors"]
    assert [(row["dni"], row["action"]) for row in preview["changes"]] == [
        ("80000001", "update"),
        ("01234567", "add"),
        ("80000002", "deactivate"),
    ]
    assert client.get(url).json() == initial
    saved = client.post(url, json=payload).json()
    assert [(s["name"], s["kind"]) for s in saved["students"]] == [("Uno editado", "T01"), ("Tres", "T05")]
    for path in (url, url + "/preview"):
        assert client.post(path, json=payload).status_code == 409
    payload["version"] = saved["version"]
    assert client.post(url + "/preview", json=payload).json()["changes"] == []
    payload["students_text"] += "\n80000002;Dos;Enfermería"
    changes = client.post(url + "/preview", json=payload).json()["changes"]
    assert len(changes) == 1 and changes[0]["action"] == "reactivate"
    assert client.post(url, json=payload).json()["students"][1]["kind"] == "T02"
    user.update(id=2, role="Docente")
    for path in (url, url + "/preview"):
        assert client.post(path, json=payload).status_code == 403


def test_multiple_import_errors_are_atomic(setup):
    client, _ = setup
    url = "/api/students"
    before = client.get(url).json()
    payload = {
        "students_text": (
            "# padrón\n80000001;Cambio\n80000001;Duplicado\n80000002;Dos;Sin catálogo\n123;Tres\n01234567;;Derecho"
        )
    }
    preview = client.post(url + "/preview", json=payload).json()
    assert not preview["changes"]
    assert len(preview["errors"]) == 4
    assert "DNI repetido en las filas 2 y 3" in preview["errors"][0]
    assert "Fila 4" in preview["errors"][1] and "catálogo" in preview["errors"][1]
    assert "Fila 5" in preview["errors"][2]
    assert "Fila 6" in preview["errors"][3] and "nombre" in preview["errors"][3]
    assert client.post(url, json=payload).status_code == 400
    for path in (url, url + "/preview"):
        assert client.post(path, json={"students_text": "   "}).status_code == 400
    assert client.get(url).json() == before


def test_registered_career_is_final(setup):
    client, user = setup
    url = "/api/admin/students/2/career"
    assert client.patch(url, json={"career": "Derecho"}).is_success
    assert client.patch(url, json={"career": "derecho"}).is_success
    assert client.patch(url, json={"career": "Enfermería"}).status_code == 409
    # No se puede liberar el DNI mediante el formato antiguo de código y DNI separados.
    payload = {"students": [{"code": "80000002", "dni": "80000003", "name": "Dos"}]}
    assert client.post("/api/students", json=payload).status_code == 409
    saved = client.post("/api/students", json={"students_text": "80000001;Uno\n80000002;Dos"}).json()
    assert saved["students"][1]["kind"] == "T05"
    user.update(id=2, role="Docente")
    assert client.patch(url, json={"career": "Agronomía"}).status_code == 403


def test_career_change_rejects_entire_roster_even_on_reactivation(setup):
    client, _ = setup
    url = "/api/students"
    for active in (True, False):
        if not active:
            assert client.post(url, json={"students_text": "80000002;Dos"}).is_success
        before = client.get(url).json()
        for value in ("Derecho", ""):
            payload = {"students_text": f"80000002;Cambio;Derecho\n80000003;Alta\n80000001;Uno;{value}"}
            preview = client.post(url + "/preview", json=payload).json()
            assert not preview["changes"]
            assert "Fila 3" in preview["errors"][0] and "Agronomía" in preview["errors"][0]
            assert client.post(url, json=payload).status_code == 409
            assert client.get(url).json() == before
