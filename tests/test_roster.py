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
