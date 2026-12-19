import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader

from backend.profile import render

from . import claims, narrative
from .cv_quality import InvalidCV, achievements, optimize, removable, validate_pdf
from .positioning import apply_position, focus_instruction
from .scoring import Strict, ask


class Answer(Strict):
    question: str
    draft: str


class Plan(Strict):
    experiences: list[str]
    projects: list[str]
    bullets: list[str]
    skills: list[str]
    answers: list[Answer]


async def tailor(client, job, profile, questions, requirements=()):
    req_lines = [
        f"[{r.get('kind', 'other')}] {r.get('name', '')}: {', '.join(r.get('evidence_ids') or ())}"
        for r in requirements
        if isinstance(r, dict) and r.get("kind") != "contract" and r.get("name")
    ][:25]
    req_hint = (
        (" Prioritize covering these evaluated requirements and their verified bullet IDs: " + "; ".join(req_lines) + ".")
        if req_lines
        else ""
    )
    plan = await ask(
        client,
        Plan,
        focus_instruction(job.get("track"))
        + "Respect do_not_claim. Use cloud skills only in skills or short drafts. Select experience IDs in reverse-chronological order, ordered project IDs, their ordered verified bullet IDs "
        "(at least one per selected block), and exact skill item strings. No duplicates. "
        "Rank projects and bullets by relevance, clear English, verified impact and concrete contributions." + req_hint + " "
        "Draft concise answers to the supplied questions only, using verified facts only. "
        "Use TODO_COMPLETAR for missing facts. Never speculate.",
        job,
        profile,
        questions,
    )
    if sorted(a.question for a in plan.answers) != sorted(questions):
        raise ValueError("Preguntas incorrectas")
    cv = select(profile, plan)
    from backend import dynamic
    from backend.settings import settings

    report = dynamic.ranking(profile, job, requirements, job.get("track"), dynamic.inventory(settings))
    dynamic.personalize(cv, profile, report)
    optimize(cv, profile, requirements)
    return cv, plan.answers


def ordered(keys, items):
    if len(keys) != len(set(keys)) or not set(keys) <= items.keys():
        raise ValueError("Selección desconocida o duplicada")
    return [items[k] for k in keys]


def select(profile, plan):
    result = profile.model_copy(deep=True)
    result.experiences = ordered(plan.experiences, {b.id: b for b in result.experiences})
    result.projects = ordered(plan.projects, {b.id: b for b in result.projects})
    blocks = result.experiences + result.projects
    bullets = ordered(plan.bullets, {b.id: b for group in blocks for b in group.bullets if b.verified})
    if not bullets or not plan.skills:
        raise ValueError("Selección vacía")
    for group in blocks:
        group.bullets = [b for b in bullets if b in group.bullets]
        if not group.bullets:
            raise ValueError(group.id)
    categories = ordered(plan.skills, {s: g.category for g in result.skills for s in g.items})
    groups = {g.category: g for g in result.skills}
    result.skills = [
        groups[c].model_copy(update={"items": [skill for skill, cat in zip(plan.skills, categories) if cat == c]})
        for c in dict.fromkeys(categories)
    ]
    return result


def compile_once(folder):
    if shutil.which("tectonic"):
        cmd = ["tectonic", "resume.tex"]
    elif shutil.which("xelatex"):
        cmd = ["xelatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "resume.tex"]
    elif shutil.which("pdflatex"):
        cmd = ["pdflatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "resume.tex"]
    else:
        raise RuntimeError("Instala Tectonic, XeLaTeX o pdfLaTeX.")
    subprocess.run(cmd, cwd=folder, check=True, timeout=180, capture_output=True)
    try:
        return len(PdfReader(folder / "resume.pdf").pages)
    except Exception:
        raise InvalidCV({"errors": ["No se pudo abrir el PDF compilado."]}) from None


def compile_cv(profile, output, requirements=(), report=None, track=None, mode="auto"):
    cv = profile.model_copy(deep=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    removed = []
    original = narrative.fingerprints(cv)
    source = {b.id: b.text for b in achievements(cv)}
    edits = narrative.polish(cv)
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        for attempt in range(3):
            position = apply_position(cv, track, requirements, mode)
            blocks = cv.experiences + cv.projects
            bullets = achievements(cv)
            (folder / "resume.tex").write_text(render(cv), encoding="utf8")
            pages = compile_once(folder)
            if pages == 1:
                checks = validate_pdf(folder / "resume.pdf", cv, requirements, check_position=bool(position))
                checks["removed"] = removed
                checks["narrative"] = narrative.evaluate(cv, checks, edits)
                checks["narrative"]["sources"] = {b.id: original[b.id] for b in bullets}
                if position:
                    review = claims.presentation(position, {b.id: source[b.id] for b in bullets})
                    checks["claims"] = review
                    if review["errors"]:
                        checks["errors"].extend("Resumen · " + s for s in review["errors"])
                        raise InvalidCV(checks)
                    checks["positioning"] = position
                if report is not None:
                    report.update(checks)
                (folder / "resume.pdf").replace(output)
                return [b.id for b in bullets]
            if pages < 1 or len(bullets) <= 1 or attempt == 2:
                break
            drop = removable(cv, requirements, position["proof"].values() if position else ())
            if drop is None:
                break
            removed.append(drop.id)
            for group in blocks:
                group.bullets = [b for b in group.bullets if b != drop]
            cv.experiences = [g for g in cv.experiences if g.bullets]
            cv.projects = [g for g in cv.projects if g.bullets]
    raise InvalidCV({"errors": ["No se pudo ajustar a una página sin perder evidencia esencial."], "removed": removed})
