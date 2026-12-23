"""Prueba de interfaz opcional. Requiere Playwright y Chromium o Edge."""

import os
import secrets
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from test_recovery import live_app

from app import auth


def capture(locator, name):
    if os.getenv("OMR_CAPTURE_DEMO") == "1":
        target = Path("documentacion/capturas")
        target.mkdir(exist_ok=True)
        locator.screenshot(path=target / f"{name}.png", animations="disabled")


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
        expect(page.locator("#roster-table")).not_to_contain_text("Editar carrera")
        page.get_by_role("button", name="Registrar carrera").click()
        page.select_option("#career-form select", "Derecho")
        expect(page.locator("#career-area")).to_contain_text("Ciencias Sociales")
        page.click("#career-form [type=submit]")
        expect(page.locator("#roster-table")).to_contain_text("Derecho")
        expect(page.locator("#roster-table button")).to_have_count(0)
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
        capture(page.locator("#modal-students .modal-card"), "padron")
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


def test_simulation_in_browser(mysql_server, mysql_db):
    password = secrets.token_hex(16)
    with mysql_server[0].cursor() as cur:
        cur.execute("UPDATE Usuario SET ContrasenaHash=%s", (auth.password_hash(password),))

    with live_app(mysql_server, mysql_db) as server, sync_playwright() as playwright:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = playwright.chromium.launch(executable_path=str(edge) if edge.is_file() else None)
        errors = []

        def login(dni):
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.set_default_timeout(12000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(str(server.base_url))
            page.fill("#login [name=dni]", dni)
            page.fill("#login [name=password]", password)
            page.press("#login [name=password]", "Enter")
            return page

        admin = login("admin")
        admin.click("nav [data-page=exams]")
        admin.click("#btn-open-answer-key")
        admin.click("#btn-key-toggle-paste")
        admin.fill("#key-paste-input", "A" * 140)
        admin.click("#btn-key-apply-paste")
        admin.click("#modal-key-save")
        expect(admin.locator("#modal-answer-key")).to_be_hidden()
        admin.click("nav [data-page=evaluations]")
        expect(admin.locator("#refresh-admin")).to_be_enabled()
        admin.fill("#eval-form [name=title]", "Simulacro de práctica")
        admin.fill("#eval-form [name=exam_date]", "2027-01-06")
        admin.click("#eval-form button")
        admin.select_option("#assign-area", "T01")
        admin.select_option("#assign-career", "Agronomía")
        admin.fill("#assign-search", "80000001")
        admin.press("#assign-all", "Space")
        expect(admin.locator("#assign-selection")).to_contain_text("1 estudiante")
        capture(admin.locator("#assignment-panel"), "asignacion")
        admin.click("#assign-submit")
        expect(admin.locator("#assignment-table")).to_contain_text("Agronomía")
        admin.locator("#publications button").first.click()
        expect(admin.locator("#eval-status")).to_contain_text("Versión vigente 1")
        teacher = login("12345678")
        teacher.set_input_files("#files", "documentacion/demostracion/Ficha-demo.pdf")
        expect(teacher.locator("#upload")).to_be_enabled()
        capture(teacher.locator("#start"), "carga")
        teacher.click("#upload")
        expect(teacher.locator("#stat-score-count")).to_have_text("99.70", timeout=20000)
        with teacher.expect_popup() as original:
            teacher.click("#source-image")
        expect(original.value.locator("img")).to_be_visible()
        original.value.close()
        teacher.click("#reread")
        expect(teacher.locator("#viewer-status")).to_contain_text("Lectura actualizada")
        field = teacher.locator("#student-combo-input")
        field.fill("80000001")
        field.press("Escape")
        expect(field).to_have_value("")
        field.fill("80000001")
        field.press("Tab")
        expect(teacher.locator("#approve")).to_be_disabled()
        field.fill("80000001")
        field.press("ArrowDown")
        field.press("Enter")
        expect(teacher.locator("#approve")).to_be_enabled()
        capture(teacher.locator(".viewer"), "revision")
        teacher.set_viewport_size({"width": 390, "height": 844})
        teacher.click("#approve")
        expect(teacher.locator("#approve")).to_have_text("Aprobada")
        expect(teacher.locator("#approve")).to_be_disabled()
        expect(teacher.locator("#results-tbody")).to_contain_text("99.70")
        assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")
        teacher.set_viewport_size({"width": 1440, "height": 960})
        capture(teacher.locator("#results-panel"), "resultado")
        with teacher.expect_download() as download:
            teacher.click("#export-detailed")
        book = load_workbook(download.value.path().open("rb"))
        assert book["Resumen"]["G2"].value == 99.7
        admin.click("#refresh-admin")
        expect(admin.locator("#review-table")).to_contain_text("99.70")
        admin.select_option("#filter-kind", "T01")
        admin.select_option("#filter-state", "1")
        capture(admin.locator("#eval-results"), "consolidado")
        with admin.expect_download() as download:
            admin.click("#result-export")
        assert load_workbook(download.value.path().open("rb")).active["H2"].value == 99.7
        with mysql_server[0].cursor() as cur:
            cur.execute("SELECT Nota,VersionClave FROM ResultadoEvaluacion")
            assert [(float(n), v) for n, v in cur.fetchall()] == [(99.7, 1)]
        assert not errors
        browser.close()
