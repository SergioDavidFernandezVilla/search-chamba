"Run after building web with the default local API URL."

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, closing
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from backend import evaluation, history
from backend.poll import database


def start(stack, command, cwd, env, port, path):
    with socket.socket() as check:
        check.bind(("127.0.0.1", port))
    proc = subprocess.Popen(command, cwd=cwd, env=env)
    stack.callback(proc.wait, timeout=10)
    stack.callback(proc.terminate)
    for _ in range(100):
        if proc.poll() is not None:
            raise RuntimeError("Server failed to start")
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=2):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(port)


def cleanup(temp):
    # Windows can hold the SQLite handle briefly after the API process exits.
    for attempt in range(20):
        try:
            temp.cleanup()
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def main():
    repo = Path(__file__).resolve().parents[1]
    with ExitStack() as stack:
        temp = tempfile.TemporaryDirectory()
        stack.callback(cleanup, temp)
        root = Path(temp.name).resolve()
        db_path = root / "jobs.db"
        boards = root / "boards.yaml"
        boards.write_text("[]")
        profile = root / "profile.yaml"
        profile.write_bytes((repo / "config/master_profile.example.yaml").read_bytes())
        env = dict(
            os.environ,
            AUTOMATION_ENABLED="true",
            AUTOMATION_SEARCH_HOURS="0",
            AUTOMATION_GITHUB_HOURS="0",
            CHAMBA_GITHUB_TOKEN="",
            GITHUB_APP_CLIENT_ID="",
            AUTOMATION_GMAIL_MINUTES="0",
            AUTOMATION_CALENDAR_MINUTES="0",
            AUTOMATION_DAILY_HOUR="0",
            AUTOMATION_BACKUP="false",
            DATABASE_PATH=str(db_path),
            COMPANIES_CONFIG_PATH=str(boards),
            MASTER_PROFILE_PATH=str(profile),
            LLM_API_KEY="",
            RESUMES_OUTPUT_DIR=str(root / "pdf"),
            API_PORT="8000",
            API_HOST="127.0.0.1",
            MIN_MATCH_SCORE="75",
        )
        with closing(database(db_path)) as db, db:
            db.execute("INSERT INTO companies VALUES(1,'Ejemplo','lever','ejemplo',1,NULL)")
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,first_seen_at)
                VALUES(1,?,?,'https://example.org','Python remoto',?,'2026-01-01')""",
                [(str(i), f"Backend {i:02}", str(i)) for i in range(31)],
            )
            db.execute("INSERT INTO task_runs(kind) VALUES ('sync')")
            db.execute("UPDATE jobs SET match_score=65 WHERE id=1")
            db.execute("""UPDATE jobs SET published_at=datetime('now','-1 day'),title='Backend 00',
                description='Python, Kubernetes. Annual salary USD 90,000 to USD 120,000',
                content_hash='market-1' WHERE id=1""")
            benchmark = root / "jobs-evaluation"
            evaluation.sample(db, benchmark, 1)
            db.execute("UPDATE jobs SET match_score=64 WHERE id=3")
            evaluation.field_sample(db, benchmark)
            db.execute("UPDATE jobs SET match_score=NULL WHERE id=3")
            evaluation.dump(benchmark / "labels.json", {"1": {"fit": True, "source": "assistant"}})
        start(stack, [sys.executable, "-m", "backend.api"], repo, env, 8000, "/activity")
        start(stack, ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3000"], repo / "web", env, 3000, "/")
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(channel="chromium")
        stack.callback(browser.close)
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        errors, loads = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
        page.on(
            "request",
            lambda r: loads.append(r.url) if r.url.split("?")[0].endswith(("/jobs", "/applications", "/learning", "/contacts")) else None,
        )
        page.route(
            "**/*", lambda r: r.continue_() if r.request.url.startswith(("http://127.0.0.1:3000/", "http://127.0.0.1:8000/")) else r.abort()
        )
        page.goto("http://127.0.0.1:3000", wait_until="networkidle")
        assert sorted(url.split("?")[0].split("/")[-1] for url in loads) == ["applications", "contacts", "jobs", "learning"], loads

        assert any(url.endswith("/jobs?view=today") for url in loads), loads
        assert not any(url.endswith("/jobs") for url in loads), loads

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click(timeout=5000)

        expect(page.get_by_text("Automatización local · Activa")).to_be_visible()
        expect(page.get_by_text("Calendar desactivado", exact=False)).to_be_visible()
        page.get_by_label("Periodo del balance").select_option("90")
        with page.expect_download() as download:
            click("Exportar CSV")
        report = download.value.path().read_text(encoding="utf-8-sig")
        assert "Últimos 90 días,Envíos" in report and "Backend 00" not in report
        page.emulate_media(media="print")
        expect(page.locator(".print-title")).to_be_visible()
        expect(page.locator(".day-grid")).to_be_hidden()
        expect(page.locator("header").first).to_be_hidden()
        archived = page.pdf()
        assert archived.startswith(b"%PDF")
        pdf = root / "sample.pdf"
        pdf.write_bytes(archived)
        with closing(database(db_path)) as db, db:
            history.archive_cv(db, 1, "market-1", "backend_fullstack", pdf, history.sha256(archived).hexdigest())
            report = dict(
                engine="gemini",
                language="en",
                headline="Backend Engineer",
                percent=80,
                diagnosis=dict(
                    quality=87,
                    weights=dict(technical=100),
                    components=dict(technical=100),
                    questions=[],
                    writing_checks=[],
                    review_needed=True,
                ),
                screening=dict(provider=None, required=None, risks=[], restrictions=[], hint="Revisar formulario"),
                ats=dict(
                    keywords=dict(
                        percent=100,
                        found=1,
                        total=1,
                        terms=[dict(term="python", kind="mandatory", hit=["python"], equivalent=False)],
                        context=[],
                    ),
                    goal=95,
                    keyword_target=True,
                    readability=100,
                    checked_fields=12,
                    linked=2,
                    achievements=2,
                    traceability=100,
                ),
                earned=4,
                total=5,
                supported_percent=100,
                contracts=[],
                requirements=[dict(name="Python", state="included", weight=4), dict(name="Go", state="unverified", weight=1)],
            )
            db.execute("INSERT INTO tailored_cv_reports VALUES(1,'old',?)", (json.dumps(report),))
            db.execute(
                "INSERT INTO ats_documents(version_id,docx,digest,packet) VALUES(1,?,?,?)",
                (b"test-word", history.sha256(b"test-word").hexdigest(), "{}"),
            )
        page.emulate_media(media="screen")
        page.set_viewport_size({"width": 375, "height": 812})
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        click("Más")
        click("Configuración")
        click("Inventario de GitHub")
        expect(page.get_by_text("Falta GITHUB_APP_CLIENT_ID", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        click("Volver a configuración")
        # Simulate the account boundary without using real tokens or private projects.
        simulated = {"configured": True, "app": False, "login": None, "items": []}
        example = dict(id=42, name="example/private-demo", private=True)

        def inventory(route):
            body = route.request.post_data_json
            action = body["action"]
            if action == "connect":
                simulated.update(login="example", owner=21)
            if action == "discover":
                return route.fulfill(json={"items": [example], "more": False})
            if action == "select":
                assert body["key"] == 42 and body["policy"] in ("local", "excluded")
                simulated["items"] = [dict(example, policy="local", history=[])] if body["policy"] == "local" else []
            if action == "sync":
                simulated["items"][0].update(
                    snapshot=dict(
                        sha="a" * 40,
                        branch="main",
                        own=3,
                        limited=False,
                        tests=8,
                        benchmarks=2,
                        manifests=1,
                        architecture=["API"],
                        technologies=["FastAPI"],
                        latest="2026-02-01T00:00:00Z",
                    )
                )
            route.fulfill(json=simulated)

        page.route("**/github/inventory", inventory)
        click("Inventario de GitHub")
        click("Conectar con token local")
        click("Explorar repositorios")
        click("Añadir solo local")
        expect(page.get_by_text("Sin analizar", exact=False)).to_be_visible()
        click("Sincronizar selección")
        expect(page.get_by_text("Tecnologías · FastAPI", exact=False)).to_be_visible()
        expect(page.get_by_role("option", name="Permitir borrador público")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        page.once("dialog", lambda dialog: dialog.accept())
        click("Excluir")
        expect(page.get_by_text("Mis proyectos · 0")).to_be_visible()
        click("Volver a configuración")
        page.unroute("**/github/inventory", inventory)
        click("Editar perfil profesional")
        page.get_by_label("Titular", exact=True).fill("Ingeniería de software")
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        page.once("dialog", lambda dialog: dialog.accept())
        click("Guardar perfil")
        expect(page.get_by_text("Perfil guardado.", exact=False)).to_be_visible()
        click("Versiones")
        expect(page.locator(".profile-edit button").filter(has_text="UTC")).to_have_count(1)
        click("Importar")
        page.get_by_label("Importar CV").set_input_files(dict(name="demo.pdf", mimeType="application/pdf", buffer=page.pdf()))
        expect(page.get_by_text("Texto extraído")).to_be_visible()
        click("Volver a configuración")
        click("Continuar")
        page.get_by_label("Mostrar desde").fill("54")
        click("Continuar")
        page.get_by_label("Límite diario").fill("0.20")
        page.get_by_label("Máximo de tokens de salida").fill("8192")
        click("Guardar preferencias")
        expect(page.get_by_text("Preferencias guardadas.", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        page.set_viewport_size({"width": 1440, "height": 950})
        click("Ir a Hoy")
        click("Más")
        click("Registro de actividad")
        page.get_by_text("Consumo y evaluación de IA").click()
        expect(page.get_by_text("Aún no se han registrado llamadas.")).to_be_visible()
        page.get_by_text("Histórico · 1 caso", exact=False).click(timeout=5000)
        expect(page.get_by_text("Falsos negativos (1)", exact=False)).to_be_visible()
        page.get_by_label("Simular umbral").select_option("60")
        expect(page.get_by_text("Falsos negativos (0)", exact=False)).to_be_visible()
        page.get_by_label("Solo mis etiquetas").check()
        expect(page.get_by_text("Histórico · 0 casos", exact=False)).to_be_visible()
        page.get_by_text("Historial de ejecuciones").click()
        expect(page.get_by_text("Interrumpida", exact=False)).to_be_visible()
        click("Cerrar registro")
        page.get_by_role("button", name="Por revisar").first.click(timeout=5000)
        page.get_by_role("button", name="Evaluar este orden").first.click(timeout=5000)
        expect(page.get_by_text("¿Dedicarías tiempo", exact=False)).to_be_visible()
        click("No")
        expect(page.get_by_text("1 de 31 etiquetadas", exact=False)).to_be_visible()
        click("Más")
        click("Calibración")
        click("Resumen de fuentes y duplicados")
        expect(page.get_by_text("Resultados por fuente", exact=True)).to_be_visible()
        click("Muestra ampliada")
        expect(page.get_by_text("0 de 1 etiquetadas", exact=False)).to_be_visible()
        click("Afinidad técnica")
        expect(page.get_by_label("Muestra", exact=True)).to_have_value("technical")
        expect(page.get_by_role("button", name="Sí", exact=True).first).to_be_enabled()
        expect(page.get_by_text("¿Encaja con tu experiencia", exact=False)).to_be_visible()
        page.keyboard.press("s")
        expect(page.get_by_text("1 de 1 etiquetadas", exact=False)).to_be_visible()
        with page.expect_download() as download:
            click("Exportar informe JSON")
        assert "Backend 00" not in download.value.path().read_text(encoding="utf8")
        click("Más")
        click("Mercado")
        expect(page.get_by_text("Mercado laboral", exact=True)).to_be_visible()
        expect(page.get_by_text("Kubernetes", exact=True)).to_be_visible()
        page.get_by_label("Periodo salarial").select_option("month")
        page.get_by_label("MXN por USD").fill("20")
        expect(page.locator(".market table").first).to_contain_text("175,000")
        page.get_by_label("Especialidad de mercado").select_option(label="Backend")
        expect(page.get_by_text("Salarios publicados")).to_be_visible()
        page.set_viewport_size({"width": 375, "height": 812})
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        page.set_viewport_size({"width": 1440, "height": 950})
        page.get_by_text("Consultar ejemplos por moneda").click()
        page.locator(".market details button").filter(has_text="Backend 00").first.click()
        expect(page.locator(".detail")).to_contain_text("Backend 00")
        click("CV y respuestas")
        expect(page.locator(".cv-meter strong")).to_have_text(["100%", "80%"])
        expect(page.locator(".ats-diagnosis")).to_contain_text("87/100")
        with page.expect_download(timeout=8000) as word:
            page.get_by_role("link", name="Descargar Word").click()
        assert word.value.path().read_bytes() == b"test-word"
        page.get_by_text("Revisar palabras clave del PDF", exact=True).click()
        expect(page.locator(".tailored details").filter(has_text="Revisar palabras clave del PDF")).to_contain_text("python")
        page.get_by_text("Ver requisitos y cálculo", exact=True).click()
        expect(page.locator(".cv-item").last).to_contain_text("Sin evidencia")
        with page.expect_download(timeout=8000) as draft:
            page.locator(".tailored .cv-save").click()
        assert draft.value.path().read_bytes() == archived
        click("Consultar versiones del CV")
        with page.expect_download(timeout=8000) as download:
            click("Descargar CV #1")
        assert download.value.path().read_bytes() == archived
        click("Análisis")
        page.get_by_label("Estado", exact=True).select_option("new")
        expect(page.locator(".job")).to_have_count(30)
        click("Siguiente")
        expect(page.locator(".job")).to_have_count(1)
        click("Anterior")
        page.get_by_label("Buscar vacantes").fill("Backend 30")
        expect(page.locator(".job")).to_have_count(1)
        expect(page.locator(".detail")).to_contain_text("Backend 30")
        click("CV y respuestas")
        page.get_by_text("Correo de esta candidatura", exact=True).click()
        expect(page.get_by_text("Preferencias de esta vacante")).to_be_visible()
        click("Proyectos")
        expect(page.get_by_text("Proyectos para el CV")).to_be_visible()
        click("Descripción")
        expect(page.locator(".detail")).to_contain_text("Python remoto")
        click("Notas")
        page.locator("textarea").fill("Ejemplo E2E")
        page.on("dialog", lambda dialog: dialog.accept())
        click("Marcar como enviada")
        expect(page.get_by_text("Envío registrado localmente")).to_be_visible()
        with closing(database(db_path)) as db, db:
            db.execute("""INSERT INTO mail_suggestions VALUES
                ('abc','thread',31,'2026-01-03T12:00:00Z','screen',0,NULL)""")
            db.execute("UPDATE jobs SET status='submitted' WHERE id=4")
            db.execute("""INSERT INTO applications(job_id,submitted_at,selected_bullets_json)
                       VALUES(4,'2025-01-01T00:00:00Z','["legacy"]')""")
            for job in (2, 3):
                db.execute("UPDATE jobs SET status='submitted' WHERE id=?", (job,))
                db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(?,'2026-01-01T00:00:00Z')", (job,))
                db.execute(
                    """INSERT INTO submission_snapshots VALUES
                    (?,'2026-01-01T00:00:00Z',?,?,?)""",
                    (job, '{"bullet_ids":["A' + str(job) + '"]}', str(job) * 64, b"test"),
                )
        page.reload(wait_until="networkidle")
        with closing(database(db_path)) as db, db:
            db.execute("""UPDATE jobs SET status='scored',match_score=80,llm_rationale_json='{}' WHERE id=1""")
        click("Más")
        click("Diagnóstico")
        expect(page.get_by_text("Evaluación anterior · Vigencia por confirmar", exact=False)).to_be_visible()
        page.get_by_label("Operación de mantenimiento").select_option("score")
        expect(page.get_by_text("IA desactivada para lotes", exact=False)).to_be_visible()
        expect(page.get_by_label("Seleccionar vacante 1", exact=True)).to_be_disabled()
        click("Seguimiento")
        expect(page.locator(".cases")).to_contain_text("Backend 30")
        page.locator(".tracking-tools > details > summary").first.click()
        with closing(database(db_path)) as db:
            assert db.execute("SELECT notes FROM applications WHERE job_id=31").fetchone() == ("Ejemplo E2E",)
        page.get_by_label("Buscar en la bandeja").fill("Sin coincidencias de prueba")
        expect(page.get_by_text("0 de 1 mensajes pendientes")).to_be_visible()
        page.get_by_label("Buscar en la bandeja").fill("")
        click("Confirmar etapa")
        expect(page.get_by_text("Etapa registrada.")).to_be_visible()
        page.get_by_text("Resultados y comparación de CV").click()
        page.get_by_text("Comparar dos CV enviados", exact=False).click()
        expect(page.locator(".cv-pair")).to_contain_text("A2")
        expect(page.locator(".cv-pair")).to_contain_text("A3")
        page.locator(".cv-pair select").first.select_option(index=2)
        expect(page.locator(".cv-pair")).to_contain_text("Sin copia verificable")
        expect(page.locator(".cv-pair")).to_contain_text("legacy")
        with closing(database(db_path)) as db:
            assert db.execute("SELECT stage FROM application_events WHERE job_id=31").fetchone() == ("screen",)
        page.locator(".cases button").filter(has_text="Backend 30").click()
        click("Registrar avance")
        page.get_by_label("Nota para el historial").fill("Prueba de seguimiento")
        page.get_by_label("Próxima acción").fill("Revisar respuesta")
        click("Guardar actualización")
        expect(page.locator(".timeline")).to_contain_text("Prueba de seguimiento")
        click("Completar")
        expect(page.locator(".timeline")).to_contain_text("Acción completada")
        assert not errors, errors

        # Exercise actual review HTTP errors and explicit confirmation in the UI.
        import yaml

        from backend.dynamic import fingerprint
        from backend.profile import Profile

        with closing(database(db_path)) as db, db:
            raw = dict(
                algorithm=history.VERSION,
                profile_revision="old",
                requirements=[
                    dict(
                        name="Rust",
                        kind="mandatory",
                        quote="Rust required",
                        quote_verified=True,
                        status="unknown",
                        explanation="Sin evidencia",
                        evidence_ids=[],
                    )
                ],
            )
            db.execute(
                "UPDATE jobs SET status='scored',match_score=100,remote_eligible='confirmed',description=?,llm_rationale_json=? WHERE id=1",
                ("Rust required", json.dumps(raw)),
            )
        review_page = browser.new_page(viewport={"width": 1440, "height": 950})
        review_errors = []
        review_page.on("pageerror", lambda err: review_errors.append(str(err)))
        review_page.goto("http://127.0.0.1:3000/jobs?job=1", wait_until="networkidle")
        detail = review_page.locator(".detail")
        expect(detail).to_contain_text("Pendiente de revalidación")
        expect(detail).to_contain_text("Cobertura histórica 0%")
        expect(detail).to_contain_text("Conformidad documental")
        with closing(database(db_path)) as db, db:
            raw["profile_revision"] = fingerprint(Profile.model_validate(yaml.safe_load(profile.read_text(encoding="utf8"))))
            db.execute("UPDATE jobs SET llm_rationale_json=? WHERE id=1", (json.dumps(raw),))
        review_page.reload(wait_until="networkidle")
        manual = detail.locator(".local-review").filter(has_text="Revisión manual e historial")
        manual.get_by_text("Revisión manual e historial", exact=True).click()
        manual.get_by_text("Rust · Por confirmar", exact=True).click()
        manual.get_by_label("Decisión").select_option("met")
        manual.get_by_label("Motivo local").fill("Verificación local")
        override = manual.get_by_role("button", name="Confirmar pese a discrepancia semántica")
        expect(override).to_have_count(0)
        manual.get_by_role("button", name="Registrar revisión").click()
        expect(manual.get_by_role("alert")).to_contain_text("Selecciona un logro verificado")
        expect(override).to_have_count(0)
        manual.get_by_label("Logro verificado para confirmar").select_option("exp_acme_b1")
        manual.get_by_role("button", name="Registrar revisión").click()
        expect(manual.get_by_role("alert")).to_contain_text("no acredita el requisito")
        expect(override).to_be_visible()
        manual.get_by_label("Motivo del override").fill("   ")
        override.click()
        expect(override).to_be_visible()
        manual.get_by_label("Motivo del override").fill("Confirmado manualmente por el candidato")
        override.click()
        expect(review_page.get_by_text("Decisión guardada.", exact=False)).to_be_visible()
        with closing(database(db_path)) as db:
            assert "Override manual" in db.execute("SELECT reason FROM requirement_reviews WHERE job_id=1").fetchone()[0]
        assert not review_errors, review_errors
        print("E2E OK")


if __name__ == "__main__":
    main()
