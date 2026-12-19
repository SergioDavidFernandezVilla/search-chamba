import argparse
import asyncio
import json
import logging
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from playwright.async_api import async_playwright
from pypdf import PdfReader

from backend.ai_usage import measure
from backend.ats import Poller
from backend.pipeline.cv_quality import digest
from backend.pipeline.privacy import KEYS
from backend.pipeline.scoring import Strict, ask
from backend.poll import database
from backend.profile import load_profile, resume_filename
from backend.settings import settings
from backend.vacancies import VerificationError, availability, check

SCAN = Path(__file__).with_name("fields.js").read_text(encoding="utf8")
HOSTS = {
    "greenhouse": {"job-boards.greenhouse.io", "boards.greenhouse.io", "job-boards.eu.greenhouse.io"},
    "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
    "ashby": {"jobs.ashbyhq.com"},
}
FIELDS = {
    "greenhouse": {
        "first_name": "first_name",
        "last_name": "last_name",
        "resume": "resume",
        "candidate-location": "location",
        "phone": "phone",
        "email": "email",
    },
    "lever": {
        "name": "name",
        "email": "email",
        "phone": "phone",
        "location": "location",
        "resume": "resume",
        "urls[linkedin]": "linkedin",
        "urls[github]": "github",
        "urls[portfolio]": "portfolio",
    },
    "ashby": {
        "_systemfield_name": "name",
        "_systemfield_email": "email",
        "_systemfield_phonenumber": "phone",
        "_systemfield_resume": "resume",
        "_systemfield_location": "location",
    },
}
ALIASES = {
    "first name": "first_name",
    "last name": "last_name",
    "full name": "name",
    "name": "name",
    "email": "email",
    "email address": "email",
    "phone": "phone",
    "phone number": "phone",
    "current location": "location",
    "location": "location",
    "location city": "location",
    "linkedin": "linkedin",
    "linkedin profile": "linkedin",
    "github": "github",
    "github profile": "github",
    "portfolio": "portfolio",
    "personal website": "portfolio",
    "resume": "resume",
    "resume cv": "resume",
    "cv": "resume",
}
TEXT = {"text", "textarea", "email", "tel", "url"}


class Mapping(Strict):
    ref: str
    answer_key: str


class Mappings(Strict):
    mappings: list[Mapping]


def trusted(url, ats):
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.hostname in HOSTS.get(ats, ())
        and parts.username is None
        and parts.netloc.lower() in (parts.hostname, parts.hostname + ":443")
    )


def identify(field, ats):
    for key in ("name", "id"):
        found = FIELDS[ats].get(field[key].lower())
        if found:
            return found
    label = re.sub(r"[^a-z0-9]+", " ", (field["question"] or field["label"]).lower()).strip()
    return ALIASES.get(label.removesuffix(" url"))


def locator(page, f):
    return page.locator(f'[data-chamba-id="{f["ref"]}"]')


async def fill(page, ats, profile, pdf=None, client=None, demo=False):
    await page.evaluate("""() => {
        window.stopAutoSubmit = e => {e.preventDefault(); e.stopImmediatePropagation()};
        window.addEventListener('submit', window.stopAutoSubmit, true);
    }""")
    try:
        return await populate(page, ats, profile, pdf, client, demo)
    finally:
        await page.evaluate("window.removeEventListener('submit', window.stopAutoSubmit, true)")


async def populate(page, ats, profile, pdf, client, demo):
    fields = await page.evaluate(SCAN)
    values = {**profile.personal, **profile.links}
    values["name"] = values["first_name"] + " " + values["last_name"]
    if demo:
        values = dict(first_name="Test", last_name="Example", name="Test Example", email="test@example.invalid", location="Mexico")
    completed, custom, files = [], {}, []

    async def write(field, value):
        if not value or "TODO_COMPLETAR" in value or "\n" in value or "\r" in value:
            return
        current = next((x for x in await page.evaluate(SCAN) if x["ref"] == field["ref"]), None)
        if current != field or current["blocked"] or current["occupied"]:
            return
        el = locator(page, field)
        if field["type"] in TEXT:
            await el.press_sequentially(value, delay=50, timeout=60000)
        elif field["type"] == "select-one" and value in field["options"]:
            await el.select_option(label=value)
        elif field["type"] == "radio" and value == field["label"]:
            await el.check()
        else:
            return
        completed.append(field["ref"])

    for f in fields:
        if f["blocked"] or f["occupied"]:
            continue
        key = identify(f, ats)
        if f["type"] == "file":
            if key == "resume":
                files.append(f)
        elif f["visible"] and key and f["type"] in TEXT:
            await write(f, values.get(key))
        elif f["visible"] and not key and f["type"] in TEXT | {"select-one", "radio"}:
            if f["type"] == "radio":
                peers = [x for x in fields if x["type"] == "radio" and x["name"] == f["name"]]
                if not f["name"] or not f["question"] or any(x["occupied"] or x["blocked"] for x in peers):
                    continue
                if f != peers[0]:
                    continue
                custom[f["ref"]] = peers
            elif f["type"] in ("text", "textarea"):
                continue  # Custom prose requires explicit human review.
            elif f["label"] or f["question"]:
                custom[f["ref"]] = [f]

    if client and custom and not demo:
        answers = {k: v for k, v in {**profile.answers, **profile.common_answers}.items() if k in KEYS and v and "TODO_COMPLETAR" not in v}
        questions = [{"ref": ref, "label": g[0]["question"] or g[0]["label"], "type": g[0]["type"]} for ref, g in custom.items()]
        try:
            result = await ask(
                client,
                Mappings,
                "Map only unambiguous professional questions to existing answer keys. "
                "Skip sensitive, legal, personal, consent and uncertain questions. "
                "Never invent keys or values.",
                {},
                profile,
                {"questions": questions, "available_keys": sorted(answers)},
            )
            for item in result.mappings:
                for f in custom.pop(item.ref, []):
                    await write(f, answers.get(item.answer_key))
        except (httpx.HTTPError, ValueError, KeyError):
            print("Preguntas adicionales pendientes de revisión manual.")
    if pdf and not demo and len(files) == 1:
        f = files[0]
        if f in await page.evaluate(SCAN):
            path = Path(pdf)
            await locator(page, f).set_input_files(
                {"name": resume_filename(profile, ext="pdf"), "mimeType": "application/pdf", "buffer": path.read_bytes()}
            )
            completed.append(f["ref"])
    after = await page.evaluate(SCAN)
    await page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
    return len(completed), sum(x["blocked"] for x in after)


async def run(job_id, smoke, revision=None):
    with closing(database()) as db:
        db.row_factory = sqlite3.Row
        if not smoke:
            if availability(db, job_id)["state"] in ("closed", "expired"):
                raise VerificationError("La vacante figura cerrada o vencida. Revalídala antes de continuar.")
            async with httpx.AsyncClient(timeout=25) as verification:
                result = await check(db, job_id, Poller(verification))
            if result["state"] != "active":
                raise VerificationError("Vigencia sin confirmar. No se abrió el formulario. Revisa la vacante en Análisis.")
            from backend.pipeline import final_review

            report = final_review.inspect(db, job_id, settings.resumes_output_dir, load_profile(), settings.min_match_score)
            if revision is None:
                for message in report["errors"] + report["warnings"]:
                    print(message)
                if not report["errors"] and input("¿Verificaste CV, preguntas y respuestas? [sí/no] ") == "sí":
                    revision = report["revision"]
            if report["errors"] or revision != report["revision"]:
                raise VerificationError("La candidatura cambió o falta aprobación. Repite la revisión final.")
        row = db.execute(
            """SELECT j.status,j.url,c.ats,a.resume_pdf_path,j.llm_rationale_json FROM jobs j
            JOIN companies c ON c.id=j.company_id LEFT JOIN applications a ON a.job_id=j.id
            WHERE j.id=?""",
            (job_id,),
        ).fetchone()
    if not row or not trusted(row["url"], row["ats"]):
        raise ValueError("Vacante ausente o dominio ATS no permitido")
    pdf = None
    if not smoke:
        if row["status"] != "ready_for_review" or not row["resume_pdf_path"]:
            raise VerificationError("El anuncio cambió o el CV no está listo. Ejecuta un nuevo ciclo antes de abrir el formulario.")
        pdf = Path(row["resume_pdf_path"]).resolve()
        if pdf != (settings.resumes_output_dir / f"{job_id}.pdf").resolve() or len(PdfReader(pdf).pages) != 1:
            raise ValueError("PDF inválido")
        report = json.loads(row["llm_rationale_json"] or "{}").get("cv_report")
        if report and report.get("sha256") != digest(pdf):
            raise ValueError("El PDF no coincide con la versión validada.")
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            "" if smoke else settings.chrome_profile_dir, headless=False, slow_mo=settings.playwright_slow_mo_ms, service_workers="block"
        )
        try:
            page = context.pages[0]
            await page.goto(row["url"], wait_until="domcontentloaded", timeout=60000)
            await page.locator("input[type=email],input[name=email],input[id=email],input[type=text]").first.wait_for(timeout=20000)
            if not trusted(page.url, row["ats"]):
                raise ValueError("Redirección fuera del ATS")
            if smoke:
                await context.set_offline(True)
            try:
                profile = load_profile()
                if not smoke:
                    with closing(database()) as db:
                        db.row_factory = sqlite3.Row
                        report = final_review.inspect(db, job_id, settings.resumes_output_dir, profile, settings.min_match_score)
                        from backend.identities import resolve

                        profile.personal["email"] = resolve(db, job_id, profile.personal["email"])["form"]
                        if report["errors"] or revision != report["revision"]:
                            raise VerificationError("Repite la revisión final. No se prellenó el formulario.")
                async with httpx.AsyncClient() as client:
                    with closing(database()) as metrics, measure(metrics, job_id):
                        count, blocked = await fill(page, row["ats"], profile, pdf, client, smoke)
                print(row["ats"], "completados", count, "sensibles", blocked, flush=True)
                if smoke:
                    badges = await page.get_by_text("REVISAR MANUALMENTE", exact=True).count()
                    borders = await page.locator("[data-review-required]").evaluate_all(
                        "els=>els.filter(e=>getComputedStyle(e).borderTop==='3px solid rgb(239, 68, 68)').length"
                    )
                    print("Badges", badges, "bordes", borders)
                    if blocked and not (badges and borders):
                        raise ValueError("Falta el resaltado")
                    actual = await page.locator("input").evaluate_all(
                        "els=>els.filter(e=>['Test','Example','Test Example','test@example.invalid','Mexico'].includes(e.value)).length"
                    )
                    print("Valores sintéticos verificados:", actual)
                    if not actual:
                        raise ValueError("No se verificaron campos")
            except Exception as exc:
                if smoke:
                    raise
                logging.warning("Prellenado parcial (%s)", type(exc).__name__)
                print("Prellenado parcial. Revisa los campos pendientes.")
            if not smoke:
                print("Revisa los campos, CAPTCHA y envío manual. Cierra la pestaña al terminar.", flush=True)
                if not page.is_closed():
                    await page.wait_for_event("close", timeout=0)
        finally:
            await context.close()


async def scan_questions(url, ats):
    from backend.pipeline.form_questions import detect

    parts = urlsplit(url)
    if ats not in {"lever", "ashby"} or not trusted(url, ats):
        return []
    suffix = "/apply" if ats == "lever" else "/application"
    path = parts.path.rstrip("/")
    url = parts._replace(path=path.removesuffix(suffix) + suffix, query="", fragment="").geturl()

    async def restrict(route):
        req = route.request
        if req.method != "GET" or not trusted(req.url, ats):
            return await route.abort()
        response = await route.fetch(max_redirects=0, timeout=12000)
        if 300 <= response.status < 400:
            return await route.abort()
        await route.fulfill(response=response)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            context = await browser.new_context(service_workers="block")
            await context.route("**/*", restrict)
            page = await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            await page.wait_for_selector("textarea,input[type=text]", timeout=6000)
            return detect(await page.evaluate(SCAN))
        finally:
            await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job_id", type=int)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.job_id, args.smoke))
