import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from backend.backup import create, restore
from backend.poll import database


class Backups(unittest.TestCase):
    def test_wal_roundtrip(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cfg = SimpleNamespace(
            database_path=root / "test.db",
            master_profile_path=root / "profile.yaml",
            companies_config_path=root / "boards.yaml",
            resumes_output_dir=root,
        )
        cfg.master_profile_path.write_text("name: example")
        cfg.companies_config_path.write_text("[]")
        (root / "1.pdf").write_bytes(b"test")
        archive, target = root / "backup.zip", root.resolve() / "restored"
        with closing(database(cfg.database_path)) as db:
            with db:
                db.execute("INSERT INTO companies VALUES(1,'A','lever','a',1,NULL)")
                db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,first_seen_at)
                           VALUES(1,'a','Backend','url','description','hash','2026-01-01')""")
                db.execute("INSERT INTO applications(job_id,resume_pdf_path,notes) VALUES(1,'old','saved')")
            create(archive, cfg, cfg.companies_config_path)
        (root / "1.pdf").unlink()
        incomplete = root / "missing.zip"
        with self.assertRaisesRegex(ValueError, "Falta"):
            create(incomplete, cfg, cfg.companies_config_path)
        self.assertFalse(incomplete.exists())
        self.assertFalse(target.exists())
        restore(archive, target)
        self.assertEqual((target / "resumes/1.pdf").read_bytes(), b"test")
        self.assertEqual((target / "master_profile.yaml").read_text(), "name: example")
        with closing(sqlite3.connect(target / "jobs.db")) as db:
            self.assertEqual(
                db.execute("SELECT notes,resume_pdf_path FROM applications").fetchone(), ("saved", str(target / "resumes/1.pdf"))
            )
        with self.assertRaises(FileExistsError):
            restore(archive, target)
        damaged = root / "damaged.zip"
        with ZipFile(archive) as src, ZipFile(damaged, "x") as out:
            for name in src.namelist():
                out.writestr(name, b"changed" if name.endswith(".pdf") else src.read(name))
        with self.assertRaises(ValueError):
            restore(damaged, root / "other")
        with ZipFile(archive, "a") as out:
            out.writestr("../extra", "invalid")
        with self.assertRaises(ValueError):
            restore(archive, root / "other")
        self.assertFalse((root / "other").exists())

    def test_publish_rollback(self):
        from unittest.mock import Mock

        from backend.pdf_store import publish

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target, staged = root / "1.pdf", root / "stage"
        db = Mock()
        db.commit.side_effect = sqlite3.OperationalError("disk full")
        for old in (None, b"previous"):
            if old:
                target.write_bytes(old)
            staged.write_bytes(b"new")
            with self.assertRaises(sqlite3.OperationalError):
                publish(db, staged, target)
            self.assertEqual(target.read_bytes() if target.exists() else None, old)

    def test_interrupted_publish(self):
        from backend.pdf_store import prepare, recover

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target, staged = root / "1.pdf", root / "stage"
        target.write_bytes(b"before")
        staged.write_bytes(b"after")
        prepare(staged, target)
        staged.replace(target)
        with closing(database(root / "test.db")) as db:
            recover(db, root)
            recover(db, root)
        self.assertEqual(target.read_bytes(), b"before")
