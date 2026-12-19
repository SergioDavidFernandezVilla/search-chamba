from contextlib import closing

from fastapi import APIRouter

from backend import networking
from backend.api_dependencies import connect

router = APIRouter()


@router.get("/contacts")
def contacts():
    with closing(connect()) as db:
        return networking.contact_list(db)


@router.post("/contacts", status_code=201)
def new_contact(body: networking.Contact):
    with closing(connect()) as db, db:
        return networking.save_contact(db, body)


@router.put("/contacts/{key}")
def edit_contact(key: int, body: networking.Contact):
    with closing(connect()) as db, db:
        return networking.save_contact(db, body, key)


@router.post("/contacts/{key}/remove")
def remove_contact(key: int, body: networking.Revision):
    with closing(connect()) as db, db:
        return networking.remove_contact(db, key, body)


@router.get("/contacts/{key}/events")
def contact_events(key: int):
    with closing(connect()) as db:
        return networking.timeline(db, key)


@router.post("/contacts/{key}/events", status_code=201)
def interact(key: int, body: networking.Interaction):
    with closing(connect()) as db, db:
        return networking.interaction(db, key, body)


@router.get("/jobs/{key}/channel")
def job_channel(key: int):
    with closing(connect()) as db:
        return networking.channel(db, key)


@router.put("/jobs/{key}/channel")
def set_channel(key: int, body: networking.Attribution):
    with closing(connect()) as db, db:
        return networking.attribute(db, key, body)
