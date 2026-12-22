"""Prueba de interfaz opcional. Requiere Playwright y Chromium o Edge."""

import secrets
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from test_recovery import live_app

from app import auth


def test_preview_in_browser(mysql_server, mysql_db):
    password = secrets.token_hex(16)
    with mysql_server[0].cursor() as cur:
        cur.execute("UPDATE Usuario SET ContrasenaHash=%s WHERE UsuarioId=1", (auth.password_hash(password),))

    with live_app(mysql_server, mysql_db) as server, sync_playwright() as playwright:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = playwright.chromium.launch(executable_path=str(edge) if edge.is_file() else None)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(str(server.base_url))
        page.fill("#login [name=dni]", "admin")
        page.fill("#login [name=password]", password)
        page.click("#login button")
        page.click("nav [data-page=students]")
        page.click("#btn-manage-students")
        editor = page.locator("#students-textarea")
        confirm = page.locator("#modal-students-save")
        editor.fill("80000001;Uno\n80000001;Duplicado\n80000002;Dos;Desconocida")
        confirm.click()
        expect(page.locator("#students-errors li")).to_have_count(2)
        draft = "80000001;Uno editado;Agronomía\n01234567;Tres;Derecho"
        editor.fill(draft)
        confirm.click()
        expect(page.locator("#students-warning")).to_be_visible()
        expect(page.locator("#students-changes tbody tr")).to_have_count(3)
        expect(page.locator("#students-changes tbody tr").first).to_contain_text("80000002")
        expect(page.locator("#roster-table")).not_to_contain_text("Tres")
        page.click("#modal-students-cancel")
        expect(editor).to_have_value(draft)
        page.set_viewport_size({"width": 390, "height": 844})
        confirm.click()
        expect(confirm).to_have_text("Confirmar y guardar")
        expect(confirm).to_be_in_viewport()
        confirm.click()
        expect(page.locator("#modal-students")).to_be_hidden()
        page.reload()
        page.click("nav [data-page=students]")
        expect(page.locator("#roster-table")).to_contain_text("01234567")
        expect(page.locator("#roster-table")).not_to_contain_text("80000002")
        assert not errors
        browser.close()
