"""Local independent extraction and native Word generation. Never persist extracted contact data in reports."""

import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import pymupdf
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pdfminer.high_level import extract_text

from .assistant_cv import contact_line, experience_parts, link_items, localized_category, localized_languages
from .cv_quality import compact, excluded_link

PDF_LOCK = Lock()
LIGATURE_RX = re.compile(r"[\ufb00-\ufb06]")


def sections(cv, language, projects_first):
    es = language == "es"
    p = cv.personal
    yield "name", p["first_name"] + " " + p["last_name"]
    yield "title", p["headline"]
    yield "contact", contact_line(cv)
    links = " | ".join(label for _, label in link_items(cv))
    if links:
        yield "links", links
    yield "section", "Perfil profesional" if es else "Summary"
    yield "summary", cv.summary
    yield "section", "Habilidades técnicas" if es else "Technical skills"
    for group in cv.skills:
        yield "skills", localized_category(group.category, language) + ": " + ", ".join(group.items)
    blocks = [
        ("Experiencia" if es else "Experience", cv.experiences),
        ("Proyectos seleccionados" if es else "Selected projects", cv.projects),
    ]
    for heading, items in reversed(blocks) if projects_first else blocks:
        if items:
            yield "section", heading
        for item in items:
            if hasattr(item, "company"):
                yield "job", " | ".join(experience_parts(item))
            else:
                stack = (getattr(item, "stack", "") or "").strip()
                yield "job", f"{item.name} | {stack}" if stack else item.name
            for b in item.bullets:
                yield "achievement", b.text
    yield "section", "Educación" if es else "Education"
    yield "education", cv.education
    languages = localized_languages(cv.languages, language)
    if languages:
        yield "section", "Idiomas" if es else "Languages"
        yield "languages", languages


def _add_hyperlink(paragraph, url, label, *, size_pt=None, bold=False, color="164960"):
    rel_id = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), "Arial")
    rfonts.set(qn("w:hAnsi"), "Arial")
    rpr.append(rfonts)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if color:
        c = OxmlElement("w:color")
        c.set(qn("w:val"), color)
        rpr.append(c)
    if size_pt is not None:
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(int(round(size_pt * 2))))
        rpr.append(sz)
    run.append(rpr)
    text_el = OxmlElement("w:t")
    text_el.set(qn("xml:space"), "preserve")
    text_el.text = label
    run.append(text_el)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def paginate_docx(content):
    """Render locally with an isolated office profile. Never mistake an estimate for a measurement."""
    from backend.settings import settings

    engine = os.environ.get("CHAMBA_SOFFICE") or getattr(settings, "chamba_soffice", "") or shutil.which("soffice")
    if engine and not Path(engine).is_absolute():
        engine = str((Path(__file__).resolve().parents[2] / engine).resolve())
    if not engine:
        return None, "unavailable"
    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "resume.docx"
            source.write_bytes(content)
            subprocess.run(
                [
                    engine,
                    "-env:UserInstallation=" + (root / "profile").as_uri(),
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(root),
                    str(source),
                ],
                timeout=45,
                check=True,
                capture_output=True,
                cwd=root,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            with PDF_LOCK, pymupdf.open(root / "resume.pdf") as doc:
                return len(doc), "libreoffice"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return None, "failed"


def estimate_docx_pages(rows, font_size=10.0):
    body_pt = max(8.5, min(11.0, float(font_size)))
    chars_per_line = max(65, int(102 * (10.0 / body_pt)))
    usable_pt = (11.0 - 0.72) * 72
    total_pt = 0.0
    for kind, value in rows:
        if kind == "name":
            total_pt += 24
        elif kind == "section":
            total_pt += body_pt + 9
        elif kind == "job":
            total_pt += body_pt + 5
        else:
            width = chars_per_line - (4 if kind == "achievement" else 0)
            lines = max(1, math.ceil(len(value) / width))
            total_pt += lines * (body_pt * 1.12) + 2
    return max(1, math.ceil(total_pt / usable_pt))


def _docx_text(doc):
    lines = []
    for p in doc.paragraphs:
        text = "".join(node.text or "" for node in p._p.iter(qn("w:t")))
        lines.append(text)
    return "\n".join(lines)


def word(rows, *, font_size=10.0, links=None, project_urls=None):
    body_pt = max(8.5, min(10.5, float(font_size)))
    scale = body_pt / 10.0
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.36)
    section.left_margin = section.right_margin = Inches(0.54)
    for name in ("Normal", "Heading 1", "Heading 2", "Title", "List Bullet"):
        style = doc.styles[name]
        style.font.name = "Arial"
        base = {"Title": 17.5, "Heading 1": 10.8, "Heading 2": 10.0}.get(name, 10.0)
        style.font.size = Pt(round(base * scale, 1))
        style.font.color.rgb = RGBColor.from_string("155168" if name == "Heading 1" else "182532")
        style.paragraph_format.space_after = Pt(1)
        style.paragraph_format.space_before = Pt(3.5 if name.startswith("Heading") else 0)
        style.paragraph_format.line_spacing = 1.0
    project_urls = project_urls or {}
    for kind, value in rows:
        p = doc.add_paragraph(
            style={"section": "Heading 1", "job": "Heading 2", "name": "Title", "achievement": "List Bullet"}.get(kind, "Normal")
        )
        if kind == "links" and links:
            for idx, (url, label) in enumerate(links):
                if idx:
                    sep = p.add_run(" | ")
                    sep.font.size = Pt(round(9 * scale, 1))
                if url:
                    _add_hyperlink(p, url, label, size_pt=round(9 * scale, 1))
                else:
                    run = p.add_run(label)
                    run.font.size = Pt(round(9 * scale, 1))
            continue
        if kind == "job":
            head, sep_tok, tail = value.partition(" | ")
            url = project_urls.get(head)
            if url and not excluded_link(url):
                _add_hyperlink(p, url, head, size_pt=round(10.0 * scale, 1), bold=True)
                if sep_tok:
                    rest = p.add_run(" | " + tail)
                    rest.bold = False
                    rest.font.size = Pt(round(9.2 * scale, 1))
                continue
        run = p.add_run(value)
        run.bold = kind in ("section", "name", "title", "job")
        if kind in ("links", "contact"):
            run.font.size = Pt(round(9 * scale, 1))
        if kind == "achievement":
            p.paragraph_format.left_indent = Inches(0.17)
            p.paragraph_format.first_line_indent = Inches(-0.17)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def _spacing_ok(text, tokens):
    if not tokens:
        return True
    spaced = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    for raw in tokens:
        tok = unicodedata.normalize("NFC", raw or "").strip().casefold()
        if len(tok) < 2:
            continue
        if not re.search(r"(?<![\w+#])" + re.escape(tok) + r"(?![\w+#])", spaced):
            return False
    return True


def inspect(rows, text, *, tokens=()):
    body = compact(text)
    missing = []
    cursor = 0
    order = True
    for kind, field in rows:
        value = compact(field)
        if not value or value not in body:
            missing.append(kind)
            continue
        index = body.find(value, cursor)
        if index < 0:
            order = False
        else:
            cursor = index + len(value)
    ligatures = bool(LIGATURE_RX.search(text))
    valid = not ligatures and not any(c in text for c in ("\ufffd", "\x00", "(cid:"))
    spacing = _spacing_ok(text, tokens)
    return dict(
        percent=100 * (len(rows) - len(missing)) // len(rows),
        fields=len(rows),
        missing=missing,
        order=order,
        encoding=valid,
        ligatures=ligatures,
        spacing=spacing,
    )


def _tika_text(pdf):
    jar = os.environ.get("CHAMBA_TIKA_JAR")
    java = "java"
    if not jar:
        local = Path(sys.prefix) / "tika-3.jar"
        if local.is_file() and sha256(local.read_bytes()).hexdigest() == "c59db2203a85f3019f863ae2ece714d786d35f1c2e5852f9f0f7bf8382345857":
            jar = str(local)
            try:
                from jdk4py import JAVA

                java = str(JAVA)
            except ImportError:
                pass
    if jar and Path(jar).is_file():
        try:
            return subprocess.run([java, "-jar", jar, "--text", "-"], input=pdf, capture_output=True, timeout=20, check=True).stdout.decode(
                "utf8", "replace"
            )
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def documents(pdf, text, cv, language, first, *, full_check=True, font_size=10.0):
    rows = list(sections(cv, language, first))
    atomic = [cv.personal["email"], cv.personal["first_name"], cv.personal["last_name"]]
    atomic.extend(s for group in cv.skills for s in group.items if " " not in s)
    atomic.extend(job.company for job in cv.experiences if " " not in job.company)
    texts = {"pypdf": text}
    with PDF_LOCK, pymupdf.open(stream=pdf, filetype="pdf") as doc:
        texts["PyMuPDF"] = doc[0].get_text()
        visual = doc[0].get_text(sort=True) if full_check else ""
    docx = b""
    disabled = []
    docx_pages = estimate_docx_pages(rows, font_size)
    pages, engine = None, "preview"
    if full_check:
        proj_urls = {p.name: p.url for p in cv.projects if (getattr(p, "url", "") or "").startswith("https://")}
        docx = word(rows, font_size=font_size, links=link_items(cv), project_urls=proj_urls)
        pages, engine = paginate_docx(docx)
        texts["DOCX"] = _docx_text(Document(BytesIO(docx)))
        texts["PDFMiner"] = extract_text(BytesIO(pdf), laparams=None)
        tika = _tika_text(pdf)
        if tika is not None:
            texts["Tika"] = tika
        else:
            disabled.append("Tika")
    else:
        disabled.extend(["DOCX", "PDFMiner", "Tika"])
    from .ats_structure import verify

    checks = {name: dict(**inspect(rows, value, tokens=atomic), structure=verify(value, cv)) for name, value in texts.items()}
    if full_check and (checks["DOCX"]["percent"] != 100 or not checks["DOCX"]["order"]):
        raise LookupError("Falló la lectura del documento Word.")
    visual_order = inspect(rows, visual)["order"] if full_check else True
    return docx, dict(
        readers=checks,
        unavailable=disabled,
        readability=min(x["percent"] for x in checks.values()),
        checked_fields=len(rows),
        visual_order=visual_order,
        docx_pages=pages,
        docx_engine=engine,
        docx_estimated_pages=docx_pages,
        order=visual_order and all(x["order"] and x["encoding"] and x["spacing"] and x["structure"]["valid"] for x in checks.values()),
    )
