import asyncio
import html
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, UTC
from typing import Literal

import httpx
import uvicorn
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, TypeAdapter

from backend import history, learning, tracking, vacancies, networking, evidence, conversions
from backend.pipeline import review, positioning, form_questions as forms, final_review, strategy
from backend.pipeline.privacy import CATEGORIES
from fastapi.responses import Response
from backend.ats import Board, Poller
from backend.autofill.runner import run, trusted
from backend.pipeline.__main__ import process
from backend.pipeline.assessment import priority
from backend.pipeline.cv_quality import digest
from backend.pipeline import ghost_filter as ghost
from backend.poll import database, seed, save
from backend.profile import load_profile
from backend.settings import settings as cfg

app = FastAPI(title="Chamba")
origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET","POST","PUT"],
                   allow_headers=["Content-Type","X-Chamba"])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1","testserver"])
state = dict(running=False, browser=None, logs=[], error=None)
tasks = set()


@app.middleware("http")
async def local(req: Request, call_next):
    if req.method in ("POST","PUT") and (req.headers.get("x-chamba")!="1" or
            req.headers.get("origin") not in [None,*origins]):
        return JSONResponse({"detail":"Origen no permitido"},403)
    response = await call_next(req)
    response.headers["Cache-Control"] = "no-store"
    return response


def launch(coro):
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def log(msg):
    state["logs"].append(datetime.now().strftime("%H:%M:%S  ")+msg)
    state["logs"] = state["logs"][-200:]


def connect():
    db = database()
    db.row_factory = sqlite3.Row
    return db


base = """ FROM jobs j JOIN companies c ON c.id=j.company_id
           LEFT JOIN applications a ON a.job_id=j.id LEFT JOIN vacancy_checks v ON v.job_id=j.id """


def item(row, projects):
    data = dict(row)
    raw = data.pop("llm_rationale_json")
    data["analysis"] = json.loads(raw or "{}")
    if data.get("match_score") is not None:
        from backend.pipeline.scoring import band
        data["analysis"]["band"]=band(data["match_score"])
        data["analysis"].update(priority(data, data["analysis"], cfg.min_match_score))
        result = strategy.evaluate(data,data["analysis"],projects,raw)
        if result:
            data["analysis"]["strategy"] = result
    return {k:v for k,v in data.items() if not k.startswith("strategy_")}


@app.get("/jobs")
def jobs():
    with closing(connect()) as db:
        db.execute("BEGIN")
        projects = strategy.catalog(db)
        return [item(r,projects) for r in db.execute("""SELECT j.id,j.title,j.location,j.status,
            j.published_at,j.first_seen_at,j.remote_eligible,j.match_score,j.llm_rationale_json,
            c.name company,c.ats,coalesce(v.state,'unknown') availability,v.checked_at""" + strategy.FIELDS + base + strategy.JOINS + """ WHERE (c.active AND j.duplicate_of IS NULL AND NOT EXISTS
            (SELECT 1 FROM jobs s WHERE s.duplicate_of=j.id AND s.status='submitted'))
            OR j.status='submitted' ORDER BY j.match_score DESC,j.first_seen_at DESC""")]


def detail(id):
    with closing(connect()) as db:
        db.execute("BEGIN")
        row = db.execute("SELECT j.*,c.ats,c.name company,coalesce(v.state,'unknown') availability,v.checked_at,v.last_seen,v.closed_at,v.cause,a.notes,a.resume_pdf_path,a.drafted_answers_json"+
                         strategy.FIELDS+base+strategy.JOINS+" WHERE j.id=?",(id,)).fetchone()
        projects = strategy.catalog(db) if row and row["strategy_ids"] else {}
    if not row:
        raise HTTPException(404,"Vacante no encontrada")
    data = item(row,projects)
    data["revision"] = review.revision(row["content_hash"],row["llm_rationale_json"])
    if data["status"]=="submitted":
        with closing(connect()) as archived:
            saved = history.snapshot(archived,id)
        if saved:
            data.update({k:saved[k] for k in ("title","description","company","ats","location","url",
                                              "match_score","remote_eligible","analysis")})
            data.pop("resume_pdf_path", None)
            data.pop("drafted_answers_json", None)
            data["pdf"] = bool(saved["pdf_sha256"])
            data["can_open"] = False
            data["answers"] = saved["drafts"]
            data["description"] = re.sub("<[^>]+>","",html.unescape(data["description"]))
            return data
    path = data.pop("resume_pdf_path")
    target = cfg.resumes_output_dir / f"{id}.pdf"
    data["pdf"] = bool(path and str(target)==path and target.is_file() and
                       data["status"] in ("ready_for_review","submitted","skipped"))
    report = data["analysis"].get("cv_report")
    if report and data["pdf"] and report.get("sha256") != digest(target):
        data["pdf"] = False
        report["errors"] = ["El PDF cambió después de la validación. Vuelve a generarlo."]
    drafts = data.pop("drafted_answers_json")
    data["answers_revision"] = review.revision(data["revision"],drafts)
    data["answers"] = json.loads(drafts or "[]") if data["pdf"] else []
    data["can_open"] = (data["pdf"] and data["status"]=="ready_for_review" and
                        data["availability"] not in ("closed","expired") and trusted(data["url"],data["ats"]))
    text = html.unescape(data["description"])
    text = re.sub(r"(?i)<(?:br|/p|/div|/li|/h\d)\b[^>]*>", "\n", text)
    data["description"] = re.sub(r"\n\s*\n+", "\n\n",re.sub("<[^>]+>","",text)).strip()
    return data


@app.get("/jobs/{id}")
def job(id:int):
    return detail(id)


@app.get("/jobs/{id}/pdf")
def pdf(id:int):
    with closing(connect()) as db:
        if history.snapshot(db,id):
            return Response(history.original_pdf(db,id), media_type="application/pdf")
    if not detail(id)["pdf"]:
        raise HTTPException(404,"CV no disponible")
    return FileResponse(cfg.resumes_output_dir/f"{id}.pdf", media_type="application/pdf")


class Decision(BaseModel):
    status: Literal["submitted","skipped"]
    notes: str = Field(max_length=5000)


@app.put("/jobs/{id}")
async def decide(id:int, body:Decision):
    with closing(connect()) as db, db:
        tracking.decide_job(db, id, body.status, body.notes, cfg.resumes_output_dir, cfg.min_match_score)
    return {"status":body.status}


@app.post("/jobs/{id}/reevaluate")
def reevaluate(id:int):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    with closing(connect()) as db, db:
        changed = db.execute("""UPDATE jobs SET status='new', match_score=NULL,
            remote_eligible=NULL, llm_rationale_json=NULL
            WHERE id=? AND status IN ('scored','ready_for_review')""", (id,))
        if not changed.rowcount:
            raise HTTPException(409, "Solo se pueden reevaluar vacantes evaluadas o listas.")
    return {"status":"new"}


@app.get("/discards")
def discards():
    with closing(connect()) as db:
        return vacancies.audit(db)


class Recovery(BaseModel):
    content_hash: str
    reason: str


@app.post("/jobs/{id}/restore")
def restore(id:int,body:Recovery):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo.")
    with closing(connect()) as db, db:
        vacancies.recover(db,id,body.content_hash,body.reason)
    return {"status":"new"}


class Check(BaseModel):
    action: Literal["check","closed","expired"]="check"


@app.post("/jobs/{id}/revalidate")
async def revalidate(id:int,body:Check):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo.")
    with closing(connect()) as db:
        if body.action!="check":
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status NOT IN ('submitted','skipped')",(id,)).fetchone():
                    raise HTTPException(409,"La vacante no admite cambios.")
                vacancies.observe(db,id,body.action,datetime.now(UTC),manual=True)
                return vacancies.availability(db,id)
        async with httpx.AsyncClient(timeout=25) as client:
            return await vacancies.check(db,id,Poller(client))


@app.get("/privacy")
def privacy():
    return CATEGORIES


@app.put("/jobs/{id}/positioning")
def change_position(id:int, body:positioning.Choice):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo actual.")
    with closing(connect()) as db, db:
        return positioning.choose(db,id,body)


@app.get("/jobs/{id}/review")
def review_log(id:int):
    with closing(connect()) as db:
        return [dict(r) for r in db.execute("""SELECT name, previous_status, decision, reason,
            reviewed_at, evidence_id FROM requirement_reviews WHERE job_id=? ORDER BY id DESC""",(id,))]


@app.post("/jobs/{id}/review")
def review_requirement(id:int, body:review.Review):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo actual.")
    verified = set()
    if body.decision=="met" and body.evidence_id.strip():
        profile = load_profile()
        verified = {b.id for g in profile.experiences+profile.projects for b in g.bullets if b.verified}
    with closing(connect()) as db, db:
        return review.resolve(db,id,body,verified)


@app.get("/applications/{id}/snapshot")
def submission_snapshot(id:int):
    with closing(connect()) as db:
        original = history.snapshot(db,id)
    if not original:
        raise HTTPException(404,"Envío anterior sin copia histórica.")
    return original


@app.get("/applications/{id}/snapshot/pdf")
def submission_pdf(id:int):
    with closing(connect()) as db:
        content = history.original_pdf(db,id)
    return Response(content, media_type="application/pdf",
                    headers={"Content-Disposition":f'attachment; filename="CV-{id}.pdf"'})


@app.get("/contacts")
def contacts():
    with closing(connect()) as db:
        return networking.contact_list(db)


@app.post("/contacts",status_code=201)
def new_contact(body:networking.Contact):
    with closing(connect()) as db, db:
        return networking.save_contact(db,body)


@app.put("/contacts/{key}")
def edit_contact(key:int,body:networking.Contact):
    with closing(connect()) as db, db:
        return networking.save_contact(db,body,key)


@app.post("/contacts/{key}/remove")
def remove_contact(key:int,body:networking.Revision):
    with closing(connect()) as db, db:
        return networking.remove_contact(db,key,body)


@app.get("/contacts/{key}/events")
def contact_events(key:int):
    with closing(connect()) as db:
        return networking.timeline(db,key)


@app.post("/contacts/{key}/events",status_code=201)
def interact(key:int,body:networking.Interaction):
    with closing(connect()) as db, db:
        return networking.interaction(db,key,body)


@app.get("/jobs/{key}/channel")
def job_channel(key:int):
    with closing(connect()) as db:
        return networking.channel(db,key)


@app.put("/jobs/{key}/channel")
def set_channel(key:int,body:networking.Attribution):
    with closing(connect()) as db, db:
        return networking.attribute(db,key,body)


@app.get("/learning")
def learning_report(days:int=180):
    if days not in (0, 90, 180, 365):
        raise HTTPException(422, "Periodo no admitido.")
    with closing(connect()) as db:
        return learning.report(db, days)


@app.get("/conversions")
def conversion_report(dimension:conversions.Dimension="track",metric:conversions.Metric="interview",
                      since:datetime | None=None,mature:bool=True):
    if since and since.tzinfo is None:
        raise HTTPException(422,"Indica la zona horaria del periodo.")
    with closing(connect()) as db:
        return conversions.report(db,dimension,metric,since,mature)


@app.get("/applications")
def applications():
    with closing(connect()) as db:
        return tracking.applications(db)


@app.get("/applications/{id}/interview")
def interview(id:int):
    with closing(connect()) as db:
        return tracking.interview_context(db, id)


@app.post("/applications/{id}/events", status_code=201)
def add_event(id:int, body:tracking.Progress):
    with closing(connect()) as db, db:
        return tracking.record(db, id, body)

@app.get("/companies",response_model=list[Board],response_model_exclude_none=True)
def companies():
    return TypeAdapter(list[Board]).validate_python(yaml.safe_load(
        cfg.companies_config_path.read_text(encoding="utf8")))


@app.put("/companies")
async def change(board:Board):
    if ghost.blocked(board.model_dump()):
        raise HTTPException(409,"Empresa bloqueada")
    if state["running"]:
        raise HTTPException(409,"Espera a que termine la sincronización")
    boards = companies()
    board.name = board.name.strip()
    if not board.name:
        raise HTTPException(422,"Falta el nombre")
    for b in boards:
        if (b.ats,b.board_token)==(board.ats,board.board_token):
            b.active=board.active
            break
    else:
        boards.append(board)
    path=cfg.companies_config_path
    tmp=path.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump([b.model_dump() for b in boards],sort_keys=False,allow_unicode=True),encoding="utf8")
    tmp.replace(path)
    with closing(connect()) as db:
        seed(db)
    return [b.model_dump(exclude_none=True) for b in boards]


@app.post("/jobs/{id}/block")
async def block(id:int):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine la tarea")
    data=detail(id)
    policy=ghost.rules()
    names=policy["custom_blocked"]["company_name"]
    if data["company"] not in names:
        names.append(data["company"])
    boards=[b.model_dump() for b in companies() if not ghost.blocked(b.model_dump(),policy)]
    for path,content in [(ghost.BLOCKLIST,policy),(cfg.companies_config_path,boards)]:
        tmp=path.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(content,sort_keys=False,allow_unicode=True),encoding="utf8")
        tmp.replace(path)
    with closing(connect()) as db:
        seed(db)
        ghost.prepare(db)
    return {"blocked":data["company"]}


@app.get("/activity")
async def activity():
    return state


async def cycle(limit):
    try:
        with closing(connect()) as db:
            boards=seed(db)
            profile=load_profile()
            async with httpx.AsyncClient(timeout=40) as client:
                poller=Poller(client)

                async def collect(board):
                    now=datetime.now(UTC)
                    try:
                        found=await poller.fetch(board)
                        n,u=save(db,board,found,now,complete=True)
                        log(f"{board.name} · {n} nuevas, {u} actualizadas")
                    except Exception as exc:
                        vacancies.failed_board(db,board,now)
                        log(f"{board.name} · Error de consulta ({type(exc).__name__})")

                await asyncio.gather(*(collect(b) for b in boards))
                from backend.ingest import sync
                await sync(db,poller,log)
                metrics={}
                ghost.prepare(db,metrics=metrics)
                log(str(metrics))
                rows=db.execute("""SELECT j.*,c.name company FROM jobs j JOIN companies c
                    ON j.company_id=c.id WHERE c.active AND NOT EXISTS
            (SELECT 1 FROM vacancy_checks v WHERE v.job_id=j.id AND v.state<>'active')
            AND (j.status='new' OR
                    (j.status='scored' AND remote_eligible IN ('confirmed','likely') AND match_score>=?
                     AND json_extract(j.llm_rationale_json,'$.decision')='clear'
                     AND json_extract(j.llm_rationale_json,'$.cv_report.errors[0]') IS NULL))
                    ORDER BY j.first_seen_at DESC""",(max(75,cfg.min_match_score),)).fetchall()
                used=0
                for row in rows:
                    if limit and used>=limit:
                        break
                    try:
                        result=await process(db,client,dict(row),profile,cfg.min_match_score,cfg.resumes_output_dir)
                        used+=int(result in ("scored","ready_for_review","CV pendiente de corrección"))
                        log(f"{row['company']} · {row['title']} · "+{
                            "scored":"Evaluada","ready_for_review":"Lista para revisar"}.get(result,result))
                    except Exception as exc:
                        used+=1
                        log(f"Error en vacante {row['id']} ({type(exc).__name__})")
            log(f"Ciclo terminado · {used} procesadas con IA")
    except Exception as exc:
        state["error"]=f"No se completó el ciclo ({type(exc).__name__})"
        log(state["error"])
    finally:
        state["running"]=False


@app.post("/sync",status_code=202)
async def sync(limit:int=0):
    if state["running"] or state["browser"] or limit<0:
        raise HTTPException(409,"Hay una tarea en curso o el límite es inválido")
    state.update(running=True,logs=[],error=None)
    log("Consultando portales activos")
    launch(cycle(limit))
    return state


@app.get("/jobs/{id}/evidence")
def project_evidence(id:int):
    with closing(connect()) as db:
        db.execute("BEGIN")
        return evidence.view(db,id)


@app.put("/jobs/{id}/evidence")
def edit_evidence(id:int, body:evidence.Mutation):
    with closing(connect()) as db, db:
        return evidence.change(db,id,body)


@app.post("/jobs/{id}/final-review")
def preflight(id:int):
    with closing(connect()) as db:
        return final_review.inspect(db,id,cfg.resumes_output_dir,load_profile(),cfg.min_match_score)


class Approval(BaseModel):
    revision: str
    confirmed: Literal[True]


@app.post("/jobs/{id}/autofill",status_code=202)
async def autofill(id:int, smoke:bool=False, approval:Approval|None=None):
    data=detail(id)
    if state["browser"] or state["running"] or not (data["can_open"] or smoke and trusted(data["url"],data["ats"])):
        raise HTTPException(409,"Formulario no disponible")
    revision = approval.revision if approval else None
    if not smoke:
        final_review.require(preflight(id),revision)
    state.update(browser=id,error=None)

    async def open_form():
        try:
            await run(id,smoke,revision)
            log(f"Chromium cerrado · vacante {id}")
        except vacancies.VerificationError as exc:
            state["error"]=str(exc)
            log(state["error"])
        except Exception as exc:
            state["error"]=f"No se pudo abrir la vacante {id} ({type(exc).__name__})"
            log(state["error"])
        finally:
            state["browser"]=None
    launch(open_form())
    return state


def editable_job(id, revision=None):
    job = detail(id)
    if (job["status"]!="ready_for_review" or not job["pdf"]
            or job["availability"] in ("closed","expired")
            or (revision is not None and revision!=job["answers_revision"])):
        raise HTTPException(409,"El CV o la candidatura cambió. Recarga la vacante.")
    return job


@app.post("/jobs/{id}/questions")
async def questions(id:int):
    job = editable_job(id)
    try:
        if job["ats"]=="greenhouse":
            with closing(connect()) as db:
                token = db.execute("SELECT board_token FROM companies WHERE id=?",
                                   (job["company_id"],)).fetchone()[0]
            board = Board(name=job["company"],ats="greenhouse",board_token=token,active=True)
            async with httpx.AsyncClient(timeout=10) as client:
                response = await Poller(client).questions(board,int(job["external_id"]))
            prompts = forms.detect(dict(f,label=q["label"],required=q.get("required",False)) for q in response["questions"]
                                for f in q["fields"] if len(q["fields"])==1)
        elif job["ats"] in ("lever","ashby"):
            from backend.autofill.runner import scan_questions
            prompts = await scan_questions(job["url"],job["ats"])
        else:
            return []
        with closing(connect()) as db:
            final_review.inventory(db,job,prompts)
        return [{k:v for k,v in p.items() if k!="required"} for p in prompts]
    except Exception:
        raise HTTPException(502,"No se pudo consultar el formulario. Pega la pregunta manualmente.") from None


def answer_context(id, data):
    job = editable_job(id,data.revision)
    public = data.public()
    with closing(connect()) as db:
        row = db.execute("SELECT selected_bullets_json FROM applications WHERE job_id=? AND submitted_at IS NULL",
                         (id,)).fetchone()
    from backend.pipeline.cv_quality import achievements
    profile = load_profile()
    selected = set(json.loads(row[0] or "[]")) if row else set()
    facts = {b.id:b.text for b in achievements(profile) if b.id in selected}
    from backend.pipeline.narrative import fingerprints
    sources = job["analysis"].get("cv_report",{}).get("narrative",{}).get("sources")
    if sources is not None and sources != {k:v for k,v in fingerprints(profile).items() if k in selected}:
        raise HTTPException(409,"Los logros cambiaron. Regenera el CV antes de responder.")
    if not facts:
        raise HTTPException(409,"Regenera el CV para contar con logros verificados.")
    return job, public, profile, facts


@app.post("/jobs/{id}/draft")
async def draft_answer(id:int, data:forms.Question):
    job, public, profile, facts = answer_context(id,data)
    from backend.pipeline.scoring import ask
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            result = await ask(client,forms.FormDraft,
                positioning.focus_instruction(job["analysis"].get("track")) +
                "Answer only the supplied question in first person in the specified language and limits. "
                "Connect one concrete verified action, method and outcome to this role. Respect do_not_claim. "
                "Use only evidence for candidate facts. Cite supporting IDs in evidence_ids, not in prose. "
                "Never invent motivations, metrics or skills. If insufficient, list missing_facts and leave draft empty.",
                job,profile,(data,facts))
    except Exception:
        raise HTTPException(502,"No se pudo generar el borrador. Se conservan tus respuestas.") from None
    editable_job(id,data.revision)
    if result.missing_facts:
        raise HTTPException(422,"Falta evidencia verificada. Completa tu perfil o responde directamente en el portal.")
    checks = forms.checked(result.draft,result.evidence_ids,facts,preview=True)
    return {**public,"draft":result.draft,"evidence_ids":result.evidence_ids,"checks":checks}


@app.post("/jobs/{id}/check-answer")
def check_answer(id:int,data:forms.Answer):
    _,_,_,facts = answer_context(id,data)
    return forms.checked(data.draft,data.evidence_ids,facts,preview=True)


@app.put("/jobs/{id}/answers")
def save_answer(id:int, data:forms.Answer):
    job, public, _, facts = answer_context(id,data)
    forms.checked(data.draft,data.evidence_ids,facts)
    forms.validate_length(data.draft,public)
    report = job["analysis"].get("cv_report") or {}
    answer = dict(public,draft=data.draft,evidence_ids=data.evidence_ids,reviewed=True,
                  job_hash=job["content_hash"],cv_hash=report.get("sha256"))
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT j.content_hash,j.llm_rationale_json,a.drafted_answers_json""" + base +
            """ WHERE j.id=? AND j.status='ready_for_review' AND a.submitted_at IS NULL
            AND coalesce(v.state,'unknown') NOT IN ('closed','expired')""",(id,)).fetchone()
        if not row or review.revision(review.revision(row[0],row[1]),row[2])!=data.revision:
            raise HTTPException(409,"Hay otra versión. Recarga la vacante.")
        answers = [a for a in job["answers"] if a["question"]!=data.question]+[answer]
        raw = json.dumps(answers)
        db.execute("UPDATE applications SET drafted_answers_json=? WHERE job_id=?",(raw,id))
        return dict(answers=answers,answers_revision=review.revision(job["revision"],raw))

if __name__=="__main__":
    uvicorn.run(app,host=cfg.api_host,port=cfg.api_port,loop="asyncio")
