"""Local one-page assistant drafts. No API calls, scripts, external fonts or remote content."""

import re
from html import escape
from io import BytesIO
from urllib.parse import unquote, urlsplit

from pypdf import PdfReader

from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.cv_quality import achievements, compact, excluded_link
from backend.pipeline.ghost_filter import clean


def coverage(job, requirements, index, profile=None, cv=None):
    """Only count verified evidence visible in this PDF. Recheck each match, including rewrites."""
    technical_rows = [r for r in requirements if r["kind"] != "contract"]
    technical = [Requirement.model_validate({k: r[k] for k in Requirement.model_fields if k in r}) for r in technical_rows]
    sources = [clean(job.get(k)) for k in ("title", "location", "description")]
    full = audit(technical, sources, {key: original for key, (original, _) in index.items()}, profile)
    shown = audit(technical, sources, {key: rendered for key, (_, rendered) in index.items() if rendered}, cv)
    from .capabilities import partial_evidence

    visible = {k: v for k, (_, v) in index.items() if v}
    transfers = partial_evidence(shown, {k: index[k][0] for k in visible}, visible, cv)
    weights = {"mandatory": 4, "preferred": 2, "learnable": 1}
    earned = total = possible = 0
    rows = []
    for saved, original, current in zip(technical_rows, full, shown, strict=True):
        weight = weights[current["kind"]]
        backed = original["status"] in ("met", "equivalent") and not saved.get("manual_override")
        included = backed and current["status"] in ("met", "equivalent")
        transfer = transfers.get(len(rows)) if not backed and original["status"] == "unknown" and not saved.get("manual_override") else None
        total += weight
        possible += weight if backed else 0
        earned += weight if included else 0
        rows.append(
            dict(
                name=current["name"],
                kind=current["kind"],
                weight=weight,
                transfer=transfer,
                relation=current.get("evidence_relation"),
                evidence_ids=current.get("evidence_ids", []) if included else [],
                equivalent=included and current["status"] == "equivalent",
                reason=current["explanation"]
                if current.get("evidence_relation") in ("education", "employment", "interpersonal", "competency")
                else None,
                state="included" if included else "omitted" if backed else "unverified",
            )
        )
    partial = sum(r["weight"] for r in rows if r["transfer"])
    return dict(
        semantic_version="3.3",
        partial_count=sum(bool(r["transfer"]) for r in rows),
        partial_weight=partial,
        inclusive_percent=round(100 * (earned + partial / 2) / total) if total else None,
        percent=round(100 * earned / total) if total else None,
        supported_percent=round(100 * earned / possible) if possible else None,
        earned=earned,
        possible=possible,
        total=total,
        requirements=rows,
        contracts=[r["name"] for r in requirements if r["kind"] == "contract"],
    )


STYLE = """
@page{size:Letter;margin:0}
body{font:11pt/1.28 Arial,"Liberation Sans","DejaVu Sans",Helvetica,sans-serif;margin:0;color:#162331;
font-variant-ligatures:none;font-feature-settings:"liga" 0,"clig" 0}
main{padding:36px 48px;overflow-wrap:break-word}
h1{font-size:21pt;margin:0;letter-spacing:-.4pt}
header b{font-size:12.5pt;color:#155168}
header div{font-size:9.6pt;margin-top:3px}
h2{font-size:11pt;color:#155168;border-bottom:1px solid #a5b9c1;padding-bottom:2px;
margin:11px 0 5px;text-transform:uppercase;letter-spacing:.7pt}
h3{font-size:10.6pt;margin:6px 0 2px}
a{color:#164960;text-decoration:none}
ul{margin:2px 0 4px;padding-left:17px}
li{margin-bottom:2.5px}p{margin:2px 0}small{font-weight:400;font-size:9.4pt}
"""

CATEGORY_ES = {
    "languages": "Lenguajes",
    "programming languages": "Lenguajes de programación",
    "backend & data": "Backend y datos",
    "backend": "Backend",
    "frontend": "Frontend",
    "cloud & web": "Nube y web",
    "cloud & devops": "Nube y DevOps",
    "cloud": "Nube",
    "databases": "Bases de datos",
    "data & ai": "Datos e IA",
    "ai & ml": "IA y aprendizaje automático",
    "ai & machine learning": "IA y aprendizaje automático",
    "testing": "Pruebas",
    "testing & qa": "Pruebas y calidad",
    "tools": "Herramientas",
    "tools & platforms": "Herramientas y plataformas",
    "frameworks": "Frameworks",
    "systems": "Sistemas",
    "graphics & gpu": "Gráficos y GPU",
    "web": "Web",
}
LANG_LABELS = {
    "en": ("English", "Inglés"),
    "english": ("English", "Inglés"),
    "ingles": ("English", "Inglés"),
    "inglés": ("English", "Inglés"),
    "es": ("Spanish", "Español"),
    "spanish": ("Spanish", "Español"),
    "espanol": ("Spanish", "Español"),
    "español": ("Spanish", "Español"),
    "fr": ("French", "Francés"),
    "french": ("French", "Francés"),
    "de": ("German", "Alemán"),
    "german": ("German", "Alemán"),
    "pt": ("Portuguese", "Portugués"),
    "portuguese": ("Portuguese", "Portugués"),
}
LAYOUTS = (
    (11.0, 36, 48, 1.28),
    (10.7, 36, 48, 1.26),
    (10.4, 34, 46, 1.24),
    (10.1, 32, 44, 1.22),
    (9.8, 30, 42, 1.20),
    (9.5, 26, 40, 1.18),
)


def localized_category(category, language):
    if language == "es":
        return CATEGORY_ES.get(category.strip().casefold(), category)
    return category


def localized_languages(languages, language):
    idx = 1 if language == "es" else 0
    return " · ".join(f"{LANG_LABELS.get(k.strip().casefold(), (k, k))[idx]}: {v}" for k, v in languages.items())


def contact_line(cv):
    p = cv.personal
    parts = [f"{p['location']} ({cv.preferences.timezone})", p["email"]]
    phone = (p.get("phone") or "").strip()
    if phone and "TODO_COMPLETAR" not in phone:
        parts.append(phone)
    return " | ".join(parts)


def link_items(cv):
    items = []
    for key in ("github", "linkedin", "portfolio"):
        url = (cv.links.get(key) or "").strip()
        if not url or excluded_link(url):
            continue
        parts = urlsplit(url)
        label = unquote(url.removeprefix("https://").removeprefix("http://")).removeprefix("www.")
        safe = url if parts.scheme == "https" and parts.hostname and not parts.username else ""
        items.append((safe, label))
    return items


def experience_parts(block):
    location = (getattr(block, "location", "") or "").strip()
    return (block.role, block.company, block.dates, location) if location else (block.role, block.company, block.dates)


def markup(cv, language, projects_first):
    def tr(en, es):
        return es if language == "es" else en

    def anchor(url, label):
        parts = urlsplit(url)
        if excluded_link(url) or parts.scheme != "https" or not parts.hostname or parts.username:
            return escape(label)
        return f'<a href="{escape(url)}">{escape(label)}</a>'

    p = cv.personal
    name = escape(p["first_name"] + " " + p["last_name"])
    doc_title = f"{name} — {tr('Resume', 'CV')}"
    links = " | ".join(anchor(url, label) for url, label in link_items(cv))
    result = f"""<!doctype html><html lang="{escape(language)}"><meta charset=utf-8><title>{doc_title}</title><style>{STYLE}</style>
    <main><header><h1>{name}</h1><b>{escape(p["headline"])}</b>
    <div>{escape(contact_line(cv))}</div>
    <div>{links}</div></header>
    <h2>{tr("Summary", "Perfil profesional")}</h2><p>{escape(cv.summary)}</p>
    <h2>{tr("Technical skills", "Habilidades técnicas")}</h2>"""
    for group in cv.skills:
        cat = localized_category(group.category, language)
        result += f"<p><strong>{escape(cat)}:</strong> {escape(', '.join(group.items))}</p>"
    sections = [(tr("Experience", "Experiencia"), cv.experiences), (tr("Selected projects", "Proyectos seleccionados"), cv.projects)]
    for title, blocks in reversed(sections) if projects_first else sections:
        if not blocks:
            continue
        result += f"<h2>{title}</h2>"
        for block in blocks:
            if hasattr(block, "company"):
                role, company, dates, *rest = experience_parts(block)
                tail = f"{dates} | {rest[0]}" if rest else dates
                label = escape(f"{role} | {company}") + f" <small>| {escape(tail)}</small>"
            else:
                label = anchor(block.url or "", block.name)
                stack = (getattr(block, "stack", "") or "").strip()
                if stack:
                    label += f" <small>| {escape(stack)}</small>"
            result += "<h3>" + label + "</h3><ul>" + "".join("<li>" + escape(b.text) + "</li>" for b in block.bullets) + "</ul>"
    result += f"<h2>{tr('Education', 'Educación')}</h2><p>{escape(cv.education)}</p>"
    languages = localized_languages(cv.languages, language)
    if languages:
        result += f"<h2>{tr('Languages', 'Idiomas')}</h2><p>{escape(languages)}</p>"
    return result + "</main></html>"


def launch_browser(pw):
    from playwright.sync_api import Error

    for channel in ("chromium", "msedge", "chrome"):
        try:
            return pw.chromium.launch(channel=channel)
        except Error:
            continue
    raise LookupError("Falta Chromium, Chrome o Edge para generar el PDF local.")


def render_pdf(cv, language, projects_first, *, browser=None, meta=None):
    from playwright.sync_api import sync_playwright

    def build_with(active_browser):
        page = active_browser.new_page(viewport={"width": 816, "height": 1056}, offline=True)
        try:
            page.set_default_timeout(5000)
            page.set_content(markup(cv, language, projects_first))
            chosen = None
            height = 0.0
            for size, pad_y, pad_x, lh in LAYOUTS:
                page.add_style_tag(content=f"body{{font-size:{size}pt;line-height:{lh}}}main{{padding:{pad_y}px {pad_x}px}}")
                box = page.locator("main").bounding_box()
                height = box["height"] if box else 0.0
                if height <= 1055:
                    chosen = size
                    break
            if chosen is None:
                raise LookupError("Reduce el resumen, las habilidades o los logros para que quepan en una página.")
            if meta is not None:
                meta["font_size"] = chosen
                meta["fill_ratio"] = round(height / 1056, 2)
            return page.pdf(prefer_css_page_size=True, print_background=True)
        finally:
            page.close()

    if browser is not None:
        pdf = build_with(browser)
    else:
        with sync_playwright() as pw:
            owned = launch_browser(pw)
            try:
                pdf = build_with(owned)
            finally:
                owned.close()
    pages = PdfReader(BytesIO(pdf)).pages
    if len(pages) != 1:
        raise LookupError("El PDF supera una página. Reduce la selección.")
    content = pages[0].extract_text() or ""
    values = [cv.personal[k] for k in ("first_name", "last_name", "email", "headline")]
    phone = (cv.personal.get("phone") or "").strip()
    if phone and "TODO_COMPLETAR" not in phone:
        values.append(phone)
    values.extend([cv.summary, cv.education])
    values.extend(s for job in cv.experiences for s in (job.role, job.company, job.dates))
    values.extend(s for group in cv.skills for s in group.items)
    values.extend(b.text for b in achievements(cv))
    normalized = compact(content)
    if (
        re.search(r"todo_completar|\ufffd|\x00|\(cid:\d+\)", content, re.I)
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", cv.personal["email"])
        or not all(compact(s) and compact(s) in normalized for s in values)
    ):
        raise LookupError("El PDF no pasó la verificación de texto. Revisa el perfil y los logros.")
    return pdf, content, len(values)
