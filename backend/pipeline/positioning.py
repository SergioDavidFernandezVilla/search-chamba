"""Local positioning by role. Never add experience, seniority or unsupported tools."""

import json
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import story
from .review import revision


class Choice(BaseModel):
    track: Literal["ai_systems", "backend_fullstack", "graphics_gpu"]
    mode: story.Mode = "auto"
    revision: str = Field(min_length=64, max_length=64)


FOCUS = {
    "ai_systems": {
        "headline": "Software Engineering | AI Systems",
        "en": "I want to build AI systems where model quality, latency and cost can be measured together.",
        "es": "Me interesa construir sistemas de IA que permitan medir la calidad del modelo, la latencia y el costo en conjunto.",
        "guide": "Prioritize model evaluation, retrieval, inference, data pipelines and measurable trade-offs.",
        "question": "Describe cómo evaluarías la calidad del modelo frente al costo y la latencia.",
        "terms": (
            "LLM",
            "RAG",
            "PyTorch",
            "TensorFlow",
            "embeddings",
            "inference",
            "transformers",
            "Hugging Face",
            "machine learning",
            "vector search",
            "retrieval",
            "model evaluation",
            "AI agents",
            "ONNX",
            "Python",
        ),
    },
    "backend_fullstack": {
        "headline": "Software Engineering | Backend & Full Stack",
        "en": "I want to build reliable APIs and web applications with predictable behavior under load.",
        "es": "Me interesa desarrollar APIs y aplicaciones web que mantengan un comportamiento predecible bajo carga.",
        "guide": "Prioritize API design, database consistency, reliability, web interfaces and end-to-end delivery.",
        "question": "Explica cómo comprobaste el comportamiento de una API o una interfaz ante fallos.",
        "terms": (
            "REST",
            "API",
            "APIs",
            "FastAPI",
            "PostgreSQL",
            "SQL",
            "Redis",
            "React",
            "TypeScript",
            "Node.js",
            "Next.js",
            "GraphQL",
            "Django",
            "Spring",
            "Docker",
            "backend",
            "microservices",
            "Go",
            "Java",
            "Python",
        ),
    },
    "graphics_gpu": {
        "headline": "Software Engineering | Computer Graphics & GPU",
        "en": "I want to build rendering and GPU workloads that balance visual quality, memory use and frame time.",
        "es": "Me interesa desarrollar renderizado y cómputo en GPU equilibrando calidad visual, memoria y tiempo por cuadro.",
        "guide": "Prioritize graphics pipelines, GPU computing, shaders, memory layouts and profiling.",
        "question": "Explica qué mediste para aislar un cuello de botella en CPU o GPU y cómo validaste el resultado.",
        "terms": (
            "GPU",
            "CUDA",
            "Vulkan",
            "OpenGL",
            "WebGPU",
            "WebGL",
            "GLSL",
            "HLSL",
            "DirectX",
            "shaders",
            "rendering",
            "ray tracing",
            "SIMD",
            "graphics",
            "C++",
            "Rust",
        ),
    },
}


def contains(text, term):
    flags = 0 if term == "Go" else re.I
    return bool(re.search(r"(?<![\w+#])" + re.escape(term) + r"(?![\w+#])", text, flags))


def focus_instruction(track):
    spec = FOCUS.get(track)
    if not spec:
        return ""
    return (
        f"Target role: {spec['headline']}. {spec['guide']} "
        "Apply this focus to the CV selection and the answers. Describe only verified work. "
        "Do not infer production use, job titles, seniority or metrics from the target. "
    )


def apply_position(cv, track, requirements, mode="auto"):
    spec = FOCUS.get(track)
    if not spec:
        return None
    terms = spec["terms"]
    eligible = [t for t in terms if any(contains(s, t) for g in cv.skills for s in g.items)]

    def rank(b):
        return story.rank(b, requirements, eligible, contains, mode)

    for attr in ("experiences", "projects"):
        blocks = getattr(cv, attr)
        for group in blocks:
            group.bullets.sort(key=lambda b: (not b.verified, rank(b)))
        # Keep work experience in reverse-chronological order for ATS parsers.
        if attr == "projects":
            blocks.sort(key=lambda g: min((rank(b) for b in g.bullets if b.verified), default=(True, True, True, 1)))
    bullets = sorted((b for g in cv.experiences + cv.projects for b in g.bullets if b.verified), key=rank)
    proof = {}
    for b in bullets:
        reqs = story.links(requirements, b)
        ordered = sorted(eligible, key=lambda t: not any(contains(r.get("name", ""), t) for r in reqs))
        for term in ordered:
            if story.supported(b.text, term, contains):
                proof.setdefault(term, b.id)
            if len(proof) == 2:
                break
        if len(proof) == 2:
            break
    order = list(proof) + list(terms)

    def skill_rank(skill):
        return next((i for i, k in enumerate(order) if contains(skill, k)), len(order))

    for group in cv.skills:
        group.items.sort(key=skill_rank)
    cv.skills.sort(key=lambda g: min(map(skill_rank, g.items), default=len(order)))
    headline, en, es, info = story.compose(spec, track, mode, proof, bullets, requirements)
    cv.personal["headline"] = headline
    cv.summary = en
    return dict(track=track, headline=headline, summary=en, pitch_es=es, pitch_en=en, proof=proof, question=spec["question"], story=info)


def choose(db, key, choice):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT content_hash,llm_rationale_json FROM jobs WHERE id=?
        AND status IN ('scored','ready_for_review')""",
        (key,),
    ).fetchone()
    if not row or revision(*row) != choice.revision:
        raise HTTPException(409, "La evaluación cambió. Actualiza la vacante.")
    analysis = json.loads(row[1] or "{}")
    if analysis.get("track") not in FOCUS or not analysis.get("requirements"):
        raise HTTPException(409, "Reevalúa la vacante para obtener un análisis detallado.")
    position = (analysis.get("cv_report") or {}).get("positioning") or {}
    if (
        choice.track == analysis["track"]
        and choice.mode == analysis.get("narrative_mode", "auto")
        and position.get("story", {}).get("version") == 21
    ):
        return {"changed": False}
    analysis.setdefault("suggested_track", analysis["track"])
    analysis["track"] = choice.track
    analysis["narrative_mode"] = choice.mode
    analysis.pop("cv_report", None)
    db.execute("""UPDATE jobs SET status='scored',llm_rationale_json=? WHERE id=?""", (json.dumps(analysis), key))
    db.execute(
        """UPDATE applications SET resume_pdf_path=NULL,selected_bullets_json=NULL,
               drafted_answers_json=NULL WHERE job_id=? AND submitted_at IS NULL""",
        (key,),
    )
    return {"changed": True}
