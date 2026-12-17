from contextlib import closing
from datetime import datetime

from typing import Literal
from pydantic import BaseModel, Field, StrictBool
from fastapi import APIRouter, HTTPException, Query

from backend import conversions, learning
from backend.api_dependencies import connect


router = APIRouter()


@router.get("/learning")
def learning_report(days:int=180):
    if days not in (0, 90, 180, 365):
        raise HTTPException(422, "Periodo no admitido.")
    with closing(connect()) as db:
        return learning.report(db, days)


@router.get("/conversions")
def conversion_report(dimension:conversions.Dimension="track",metric:conversions.Metric="interview",
                      since:datetime | None=None,mature:bool=True):
    if since and since.tzinfo is None:
        raise HTTPException(422,"Indica la zona horaria del periodo.")
    with closing(connect()) as db:
        return conversions.report(db,dimension,metric,since,mature)


@router.get("/ai/summary")
def ai_summary(threshold: int | None = Query(None, ge=0, le=100), reviewed: bool = False):
    from backend import ai_usage, evaluation
    from backend.settings import settings

    with closing(connect()) as db:
        usage = ai_usage.report(db)
    cutoff = settings.min_match_score if threshold is None else threshold
    return {"usage": usage, "evaluation": evaluation.report(evaluation.folder(), cutoff, reviewed)}


@router.get("/market")
def market_report(days: int = 7, mexico: bool = False, role: str = "", months: int = 12):
    from backend import market
    from backend.profile import load_profile
    from yaml import YAMLError

    if days not in (7,14,30,90) or months not in (6,12,24,36) or role not in ("",*market.ROLES,market.OTHER):
        raise HTTPException(422, "Periodo o especialidad inválidos.")
    try:
        profile = load_profile()
    except (ValueError, OSError, YAMLError):
        profile = None
    with closing(connect()) as db:
        return market.report(db,profile,days,mexico,role,months)




class Snapshot(BaseModel):
    stage: Literal["technical","prefilter","eligibility","ranking","validation"]
    context: str = Field(min_length=1,max_length=160)
    ids: list[int] | None = Field(default=None,max_length=100)


class Annotation(BaseModel):
    label: StrictBool
    revision: int = Field(ge=0)


@router.get("/calibration")
def calibration_report(name: str="", index: int | None=Query(None,ge=0)):
    from backend import calibration
    with closing(connect()) as db:
        return calibration.dashboard(db,name,index)


@router.post("/calibration")
def freeze(body: Snapshot):
    from backend import calibration
    with closing(connect()) as db:
        return calibration.snapshot(db,body.stage,body.context,body.ids)


@router.put("/calibration/{name}/{key}")
def annotate(name:str, key:int, body:Annotation):
    from backend import calibration
    with closing(connect()) as db:
        calibration.annotate(db,name,key,body.label,body.revision)
    return True
