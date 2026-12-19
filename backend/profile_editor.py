"""Local, revision-checked profile changes and untrusted import previews."""

import os
import re
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from threading import Lock
from uuid import uuid4

import httpx
import yaml
from fastapi import HTTPException
from pypdf import PdfReader

from backend.profile import Profile
from backend.settings import settings

lock = Lock()
FIELDS = (
    "personal",
    "links",
    "summary",
    "languages",
    "education",
    "skills",
    "experiences",
    "projects",
    "preferences",
    "tracks",
    "do_not_claim",
)
GITHUB = re.compile(r"(?:https://github\.com/)?([a-zA-Z0-9-]{1,39})/([a-zA-Z0-9_.-]{1,100})/?")


def history():
    return settings.database_path.parent / (settings.database_path.stem + "-profiles")


def digest(raw):
    return sha256(raw).hexdigest()


def parse(raw):
    return Profile.model_validate(yaml.safe_load(raw.decode("utf-8-sig")))


def view(raw=None):
    current = settings.master_profile_path.read_bytes()
    profile = parse(raw or current)
    data = profile.model_dump(include=set(FIELDS))
    warnings = []
    for field in ("first_name", "last_name", "email", "location", "headline"):
        if not profile.personal.get(field) or "TODO_COMPLETAR" in profile.personal[field]:
            warnings.append("Completa " + field)
    for block in profile.experiences + profile.projects:
        if not any(b.verified for b in block.bullets):
            warnings.append(block.id + " · Sin logros confirmados")
        for b in block.bullets:
            if not b.verified:
                warnings.append(b.id + " · Pendiente de revisión")
    for key in ("skills", "experiences", "projects", "languages"):
        if not data[key]:
            warnings.append("Sin datos en " + key)
    versions = sorted((f.stem for f in history().glob("*.yaml")), reverse=True)
    from backend import dynamic

    comparison = []
    if raw or versions:
        try:
            previous = raw
            if not previous:
                path = history() / (versions[0] + ".yaml")
                if not path.is_symlink():
                    previous = path.read_bytes()
                    if not digest(previous).startswith(versions[0].split("-")[-1]):
                        raise ValueError()
            if previous:
                before, after = parse(previous), parse(current)
                for field in FIELDS:
                    if getattr(before, field) != getattr(after, field):
                        comparison.append(field)
                for group in ("projects", "experiences"):
                    a, b = [{x.id: x for x in getattr(item, group)} for item in (before, after)]
                    for identifier in sorted(a.keys() | b.keys()):
                        if a.get(identifier) != b.get(identifier):
                            label = "Añadido" if identifier not in a else "Retirado" if identifier not in b else "Editado"
                            block = b.get(identifier) or a[identifier]
                            comparison.append(label + " · " + (block.name if group == "projects" else block.company))
        except (OSError, ValueError, yaml.YAMLError):
            warnings.append("No se pudo comparar la versión anterior.")
    return dict(
        revision=digest(current),
        profile=data,
        warnings=warnings,
        versions=versions,
        comparison=comparison,
        suggestions=dynamic.suggestions(profile, dynamic.inventory(settings), settings.database_path),
    )


def preview_version(version):
    if not re.fullmatch(r"\d{8}T\d{12}Z-[0-9a-f]{12}", version):
        raise HTTPException(404, "Versión desconocida.")
    path = history() / (version + ".yaml")
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Versión no disponible.")
    raw = path.read_bytes()
    if not digest(raw).startswith(version.split("-")[1]):
        raise HTTPException(409, "El respaldo ha cambiado.")
    return view(raw)


def save(revision, data):
    with lock:
        path = settings.master_profile_path
        raw = path.read_bytes()
        if digest(raw) != revision:
            raise HTTPException(409, "El perfil cambió. Vuelve a abrirlo antes de guardar.")
        if set(data) != set(FIELDS):
            raise HTTPException(422, "Faltan campos del perfil.")
        original = parse(raw)
        profile = Profile.model_validate({**original.model_dump(), **data})
        if not all(profile.personal.get(k, "").strip() for k in ("first_name", "last_name", "email", "location", "headline")):
            raise HTTPException(422, "Completa nombre, apellidos, correo, ubicación y titular.")
        if not all(profile.links.get(k) for k in ("github", "linkedin", "portfolio")):
            raise HTTPException(422, "Revisa los enlaces profesionales.")
        if any(
            not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", b.id)
            for block in profile.projects + profile.experiences
            for b in [block, *block.bullets]
        ):
            raise HTTPException(422, "Utiliza identificadores alfanuméricos, guiones o guiones bajos.")
        if any(
            not re.fullmatch(r"https://[^\s]+", url) and "TODO_COMPLETAR" not in url
            for url in [*profile.links.values(), *(p.url for p in profile.projects)]
        ):
            raise HTTPException(422, "Los enlaces deben comenzar con https://")
        # Existing reviews refer to the exact claim, never transfer them to a rewrite.
        facts = {b.id: b.text for g in original.experiences + original.projects for b in g.bullets}
        for group in profile.experiences + profile.projects:
            for bullet in group.bullets:
                if bullet.id in facts and bullet.text != facts[bullet.id]:
                    bullet.id = "fact_" + uuid4().hex
                    bullet.es = None
                    bullet.variants = {}
        categories = [g.category.strip().casefold() for g in profile.skills]
        if len(categories) != len(set(categories)) or any(not g.items for g in profile.skills):
            raise HTTPException(422, "Cada categoría debe ser única y contener competencias.")
        if not profile.languages:
            raise HTTPException(422, "Indica al menos un idioma.")
        if profile.languages != original.languages:
            profile.answers["languages"] = ", ".join(f"{k} ({v})" for k, v in profile.languages.items())
        if profile == original:
            return view()
        encoded = yaml.safe_dump(profile.model_dump(), allow_unicode=True, sort_keys=False, width=120).encode()
        if parse(encoded) != profile:
            raise HTTPException(422, "No se pudo validar el perfil.")
        history().mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        snapshot = history() / (stamp + "-" + revision[:12] + ".yaml")
        staged = path.with_name("." + uuid4().hex + ".tmp")
        for dest, content in [(snapshot, raw), (staged, encoded)]:
            with os.fdopen(os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
                out.write(content)
                out.flush()
                os.fsync(out.fileno())
        if path.read_bytes() != raw:
            raise HTTPException(409, "El archivo cambió durante la edición.")
        staged.replace(path)
        return view()


def pdf_preview(raw):
    if not raw.startswith(b"%PDF-") or len(raw) > 5_000_000:
        raise HTTPException(422, "Selecciona un PDF de hasta 5 MB.")
    try:
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 12:
            raise ValueError()
        text = "\n".join(page.extract_text() for page in reader.pages).strip()
        if not text or len(text) > 100000:
            raise ValueError()
    except Exception:
        raise HTTPException(422, "PDF ilegible, cifrado, escaneado o de más de 12 páginas.") from None
    text = re.sub(
        r"(?<=\w)-\n(?=[a-z])",
        lambda m: (
            "-"
            if re.search(r"(?:end|to|zero|double|high|low|first|multi|full|part|real|cross|non|open)-$", m.string[: m.start() + 1])
            else ""
        ),
        text,
    )
    headings = r"SUMMARY|RESUMEN|PERFIL PROFESIONAL|TECHNICAL SKILLS|HABILIDADES|COMPETENCIAS|EXPERIENCE|EXPERIENCIA(?: LABORAL)?|SELECTED PROJECTS|PROJECTS|PROYECTOS|EDUCATION(?: & LANGUAGES)?|EDUCACIÓN|LANGUAGES|IDIOMAS"
    parts = re.split(r"(?im)^[ \t]*(" + headings + r")[ \t]*$", text)
    sections = {k.upper(): v.strip() for k, v in zip(parts[1::2], parts[2::2])}
    summary = next((sections[k] for k in ("SUMMARY", "RESUMEN", "PERFIL PROFESIONAL") if k in sections), "")
    skills = next((sections[k] for k in ("TECHNICAL SKILLS", "HABILIDADES", "COMPETENCIAS") if k in sections), "")
    groups = []
    for line in re.split(r"\n(?=[^:\n]{1,55}: )", skills):
        category, _, values = line.partition(":")
        items = [i.strip() for i in re.split(r",(?![^()]*\))", " ".join(values.split())) if i.strip()]
        if items and category.strip():
            groups.append(dict(category=category.strip(), items=items))
    return dict(
        text=text,
        summary=" ".join(summary.split()),
        skills=groups,
        bullets=[" ".join(v.split()) for v in re.findall(r"(?m)^\s*•\s*(.*(?:\n(?!•|[^\n]*github.com/|[^\n]* — |[A-Z &]+$).+)*)", text)],
    )


async def github(repo, client):
    match = GITHUB.fullmatch(repo.strip())
    if not match or match[2] in (".", ".."):
        raise HTTPException(422, "Usa propietario/repositorio o una URL pública de GitHub.")
    url = "https://api.github.com/repos/" + match[1] + "/" + match[2]
    try:
        data = (await client.get(url, follow_redirects=False)).raise_for_status().json()
        if data.get("private") is not False:
            raise ValueError()
        return dict(
            name=match[2],
            url="https://github.com/" + match[1] + "/" + match[2],
            language=data.get("language") or "",
            description=(data.get("description") or "")[:500],
        )
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(502, "No se pudo consultar el repositorio público. Comprueba el nombre y el límite de GitHub.") from None
