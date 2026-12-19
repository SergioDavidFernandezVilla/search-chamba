from contextlib import closing

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import TypeAdapter

from backend.api_dependencies import connect
from backend.api_runtime import state
from backend.api_schemas import BlockedCompany
from backend.ats import Board
from backend.job_queries import detail
from backend.pipeline import ghost_filter as ghost
from backend.poll import seed
from backend.settings import settings as cfg

router = APIRouter()


@router.get("/companies", response_model=list[Board], response_model_exclude_none=True)
def companies():
    return TypeAdapter(list[Board]).validate_python(yaml.safe_load(cfg.companies_config_path.read_text(encoding="utf8")))


@router.put("/companies", response_model=list[Board], response_model_exclude_none=True)
async def change(board: Board):
    if ghost.blocked(board.model_dump()):
        raise HTTPException(409, "Empresa bloqueada")
    if state["running"]:
        raise HTTPException(409, "Espera a que termine la sincronización")
    boards = companies()
    board.name = board.name.strip()
    if not board.name:
        raise HTTPException(422, "Falta el nombre")
    for b in boards:
        if (b.ats, b.board_token) == (board.ats, board.board_token):
            b.active = board.active
            break
    else:
        boards.append(board)
    path = cfg.companies_config_path
    tmp = path.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump([b.model_dump() for b in boards], sort_keys=False, allow_unicode=True), encoding="utf8")
    tmp.replace(path)
    with closing(connect()) as db:
        seed(db)
    return [b.model_dump(exclude_none=True) for b in boards]


@router.post("/jobs/{id}/block", response_model=BlockedCompany)
async def block(id: int):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine la tarea")
    data = detail(id)
    policy = ghost.rules()
    names = policy["custom_blocked"]["company_name"]
    if data["company"] not in names:
        names.append(data["company"])
    boards = [b.model_dump() for b in companies() if not ghost.blocked(b.model_dump(), policy)]
    for path, content in [(ghost.BLOCKLIST, policy), (cfg.companies_config_path, boards)]:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf8")
        tmp.replace(path)
    with closing(connect()) as db:
        seed(db)
        ghost.prepare(db)
    return {"blocked": data["company"]}
