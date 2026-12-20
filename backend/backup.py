"""Offline backups. Restore only into a new directory."""

import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from backend.pipeline.ghost_filter import BLOCKLIST, blocklist_source
from backend.settings import settings


def verify(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Base de datos inconsistente")
        db.execute("SELECT id FROM jobs LIMIT 1")
        db.execute("SELECT resume_pdf_path FROM applications LIMIT 1")


def create(archive, cfg=settings, blocklist=BLOCKLIST):
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder).resolve() / "jobs.db"
        with (
            closing(sqlite3.connect(cfg.database_path.resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(snapshot)) as dest,
        ):
            src.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
        verify(snapshot)
        files = {
            "jobs.db": snapshot,
            "master_profile.yaml": cfg.master_profile_path,
            "companies.yaml": cfg.companies_config_path,
            "blocklist.yaml": blocklist_source(blocklist),
        }
        for pdf in cfg.resumes_output_dir.glob("*.pdf"):
            if re.fullmatch(r"[0-9]+[.]pdf", pdf.name) and not pdf.is_symlink():
                files["resumes/" + pdf.name] = pdf
        with closing(sqlite3.connect(snapshot)) as check:
            for (key,) in check.execute("SELECT job_id FROM applications WHERE resume_pdf_path IS NOT NULL"):
                if f"resumes/{key}.pdf" not in files:
                    raise ValueError(f"Falta resumes/{key}.pdf")
        hashes = {}
        candidate = snapshot.parent / "candidate.zip"
        with ZipFile(candidate, "x", ZIP_DEFLATED) as out:
            for name, path in files.items():
                hashes[name] = checksum(path)
                out.write(path, name)
            out.writestr("manifest.json", json.dumps(hashes))
        restore(candidate, snapshot.parent / "verified")
        from shutil import copyfileobj

        with candidate.open("rb") as src, archive.open("xb") as dest_file:
            copyfileobj(src, dest_file)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def restore(archive, target):
    target = target.resolve()
    if target.exists():
        raise FileExistsError(target)
    with ZipFile(archive) as src, tempfile.TemporaryDirectory(dir=target.parent) as folder:
        root = Path(folder)
        (root / "resumes").mkdir()
        manifest = json.loads(src.read("manifest.json"))
        required = {"jobs.db", "master_profile.yaml", "companies.yaml", "blocklist.yaml"}
        if not required.issubset(manifest) or sorted(src.namelist()) != sorted([*manifest, "manifest.json"]):
            raise ValueError("Respaldo incompleto")
        for name, digest in manifest.items():
            if name not in required and not re.fullmatch(r"resumes/[0-9]+[.]pdf", name):
                raise ValueError("Archivo inesperado")
            path = root / name
            src.extract(name, root)
            if checksum(path) != digest:
                raise ValueError("Archivo dañado")
        verify(root / "jobs.db")
        with closing(sqlite3.connect(root / "jobs.db")) as db, db:
            for (job,) in db.execute("SELECT job_id FROM applications WHERE resume_pdf_path IS NOT NULL").fetchall():
                pdf = Path("resumes") / f"{job}.pdf"
                if not (root / pdf).is_file():
                    raise ValueError(f"Respaldo incompleto. Falta {pdf}")
                db.execute("UPDATE applications SET resume_pdf_path=? WHERE job_id=?", (str(target / pdf), job))
        root.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("create").add_argument("archive", type=Path)
    recovery = commands.add_parser("restore")
    recovery.add_argument("archive", type=Path)
    recovery.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.command == "create":
        create(args.archive)
    else:
        restore(args.archive, args.target)
