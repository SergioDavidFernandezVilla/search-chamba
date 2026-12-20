"""Recover interrupted local PDF publication using SQLite as the commit record."""

import os
from hashlib import sha256
from tempfile import NamedTemporaryFile


def prepare(staged, target):
    marker = target.with_suffix(".pending")
    if marker.exists():
        raise RuntimeError("Hay una publicación pendiente. Reinicia el servicio.")
    previous = target.read_bytes() if target.exists() else None
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        temp.write(sha256(staged.read_bytes()).digest())
        temp.write(b"0" if previous is None else b"1" + previous)
        temp.flush()
        os.fsync(temp.fileno())
    type(target)(temp.name).replace(marker)
    return marker


def undo(marker, target):
    raw = marker.read_bytes()
    if len(raw) < 33 or raw[32:33] not in (b"0", b"1"):
        raise ValueError("Registro de publicación incompleto")
    if target.exists() and sha256(target.read_bytes()).digest() != raw[:32]:
        if raw[32:33] == b"1" and target.read_bytes() == raw[33:]:
            marker.unlink()
            return
        raise ValueError("El archivo cambió fuera de Search Chamba")
    if raw[32:33] == b"0":
        target.unlink(missing_ok=True)
    else:
        with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            tmp.write(raw[33:])
        type(target)(tmp.name).replace(target)
    marker.unlink()


def recover(db, folder):
    with db:
        db.execute("BEGIN IMMEDIATE")
        for marker in folder.glob("*.pending"):
            if not marker.stem.isdecimal() or marker.is_symlink():
                continue
            target = marker.with_suffix(".pdf")
            row = db.execute(
                "SELECT json_extract(llm_rationale_json,'$.cv_report.sha256') FROM jobs WHERE id=?", (int(marker.stem),)
            ).fetchone()
            if row and target.is_file() and row[0] == sha256(target.read_bytes()).hexdigest():
                marker.unlink()
            else:
                undo(marker, target)


def publish(db, staged, target):
    marker = prepare(staged, target)
    try:
        staged.replace(target)
        db.commit()
    except BaseException:
        undo(marker, target)
        raise
    marker.unlink(missing_ok=True)
