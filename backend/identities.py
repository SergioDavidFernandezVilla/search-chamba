"""Local mail identities. Account labels never come from OAuth secrets."""

import hashlib
import re
import sqlite3
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from yaml import YAMLError

from backend import gmail, mailbox


class Change(BaseModel):
    action: Literal["enable", "pause", "alias", "forward", "remove", "choose"]
    account: str = "primary"
    purpose: Literal["application", "cv", "form", "network", "social"] = "application"
    email: str = Field(default="", max_length=254)


def discover(db):
    known = {r[0] for r in db.execute("SELECT account FROM mail_accounts")}
    missing = [(k,) for k in gmail.accounts() if k not in known]
    if missing:
        with db:
            db.executemany("INSERT OR IGNORE INTO mail_accounts(account) VALUES(?)", missing)


def choices(db, job):
    return dict((r[0], r[1]) for r in db.execute("SELECT purpose,email FROM mail_choices WHERE job=?", (job,)))


def resolve(db, job, profile_email):
    defaults = choices(db, 0)
    local = choices(db, job) if job else {}
    base = local.get("application") or defaults.get("application") or profile_email
    return {k: local.get(k) or local.get("application") or defaults.get(k) or base for k in ("application", "cv", "form")}


def stamp(email):
    return hashlib.sha256(email.encode()).hexdigest()


def view(db, job):
    from backend.profile import load_profile

    discover(db)
    rows = []
    for row in db.execute("SELECT * FROM mail_accounts ORDER BY account"):
        rows.append(dict(row, configured=all(p.is_file() for p in gmail.account_files(row["account"]))))
    aliases = [dict(r) for r in db.execute("SELECT * FROM mail_aliases ORDER BY email")]
    try:
        personal = load_profile().personal.get("email", "")
    except (OSError, ValueError, YAMLError):
        personal = ""
    return dict(accounts=rows, aliases=aliases, selected=choices(db, job), profile=personal, effective=resolve(db, job, personal))


def change(db, job, body):
    from backend.api_runtime import state

    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el proceso activo.")
    discover(db)
    db.execute("BEGIN IMMEDIATE")
    email = body.email.strip().lower()
    if email and not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,63}", email):
        raise HTTPException(422, "Revisa el correo.")
    if job:
        row = db.execute("SELECT status FROM jobs WHERE id=?", (job,)).fetchone()
        if not row or row[0] == "submitted" or body.action != "choose" or body.purpose in ("network", "social"):
            raise HTTPException(409, "Candidatura no editable.")
    if body.action == "choose":
        if (
            email
            and not db.execute(
                "SELECT 1 FROM mail_accounts WHERE email=? UNION SELECT 1 FROM mail_aliases WHERE email=?", (email, email)
            ).fetchone()
        ):
            from backend.profile import load_profile

            if email != load_profile().personal.get("email", "").lower():
                raise HTTPException(422, "Agrega la dirección antes de seleccionarla.")
        db.execute("DELETE FROM mail_choices WHERE job=? AND purpose=?", (job, body.purpose))
        if email:
            db.execute("INSERT INTO mail_choices VALUES(?,?,?)", (job, body.purpose, email))
    elif body.action == "remove":
        if db.execute(
            "SELECT 1 FROM mail_choices WHERE email=? AND (job=0 OR job IN (SELECT id FROM jobs WHERE status!='submitted'))", (email,)
        ).fetchone():
            raise HTTPException(409, "Cambia primero las selecciones que usan este correo.")
        db.execute("DELETE FROM mail_aliases WHERE email=?", (email,))
    elif not db.execute("SELECT 1 FROM mail_accounts WHERE account=?", (body.account,)).fetchone():
        raise HTTPException(404, "Cuenta desconocida.")
    elif body.action in ("enable", "pause"):
        db.execute("UPDATE mail_accounts SET enabled=? WHERE account=?", (body.action == "enable", body.account))
    else:
        if not email or db.execute("SELECT 1 FROM mail_accounts WHERE email=?", (email,)).fetchone():
            raise HTTPException(422, "Usa una dirección distinta de las cuentas conectadas.")
        try:
            db.execute("INSERT INTO mail_aliases VALUES(?,?,?)", (email, body.account, body.action))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Esta dirección ya está registrada.") from None


class GmailConnector:
    def connect(self, client, label):
        token = gmail.access(client, account=label)
        return gmail.address(client, token), token

    def scan(self, db, client, apps, label, token):
        return mailbox.scan(db, client, apps, label, token)


CONNECTORS = {"gmail": GmailConnector()}


def sync(db, apps, account):
    assigned = {}
    for job, email in db.execute("SELECT job,email FROM mail_choices WHERE job>0 ORDER BY job,email"):
        assigned.setdefault(job, []).append(email.lower())
    apps = [dict(a, addresses=assigned.get(a["id"], [])) for a in apps]
    discover(db)
    rows = list(db.execute("SELECT * FROM mail_accounts WHERE enabled AND (?='' OR account=?) ORDER BY account", (account, account)))
    total = dict(added=0, checked=0, limited=False, failed=0)
    attempted = 0
    for row in rows:
        label = row["account"]
        if not all(p.is_file() for p in gmail.account_files(label)):
            continue
        attempted += 1
        error = None
        try:
            with httpx.Client(timeout=15) as client:
                connector = CONNECTORS[row["provider"]]
                email, token = connector.connect(client, label)
                if row["email"] and row["email"] != email:
                    raise gmail.SetupError("Cuenta distinta. Reautoriza la dirección original.")
                with db:
                    db.execute("UPDATE mail_accounts SET email=? WHERE account=? AND (email IS NULL OR email=?)", (email, label, email))
                result = connector.scan(db, client, apps, label, token)
                for key in ("checked", "added"):
                    total[key] += result[key]
                total["limited"] |= result["limited"]
        except sqlite3.IntegrityError:
            error = "Dirección ya conectada con otra etiqueta."
        except gmail.SetupError as exc:
            error = str(exc) if str(exc).startswith("Cuenta distinta") else "Revisa el cliente OAuth y sus permisos de lectura."
        except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError):
            error = "Comprueba la conexión y vuelve a autorizar esta cuenta."
        with db:
            db.execute("UPDATE mail_accounts SET checked=CURRENT_TIMESTAMP,error=? WHERE account=?", (error, label))
        total["failed"] += int(bool(error))
    if not attempted:
        raise HTTPException(409, "Conecta o activa una cuenta de Gmail.")
    if attempted == total["failed"]:
        raise HTTPException(502, "No se pudo sincronizar. Revisa el diagnóstico de cada cuenta.")
    return total
