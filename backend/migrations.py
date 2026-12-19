"""Transactional, forward-only migrations for local SQLite databases."""

import sqlite3
from pathlib import Path

VERSION = 10


def execute_schema(db, sql):
    statement = ""
    for line in sql.splitlines(True):
        if line.startswith(("PRAGMA ", "-- End mail identities")):
            continue
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Esquema incompleto")


def answer_history(db):
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
    execute_schema(db, schema.split("-- Answer history\n", 1)[1].split("-- CV versions", 1)[0])


def cv_versions(db):
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
    execute_schema(db, schema.split("-- CV versions\n", 1)[1])


def bootstrap(db):
    execute_schema(db, Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))
    if "duplicate_of" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
        db.execute("ALTER TABLE jobs ADD COLUMN duplicate_of INTEGER REFERENCES jobs(id)")
    db.execute("CREATE INDEX IF NOT EXISTS duplicate_status ON jobs(duplicate_of,status)")


def compatibility(db):
    db.execute("""CREATE TABLE IF NOT EXISTS assessment_history(
        id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, reason TEXT NOT NULL,
        content_hash TEXT NOT NULL, status TEXT NOT NULL, match_score INTEGER,
        remote_eligible TEXT, analysis TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS previous_assessment ON assessment_history(job_id,id)")
    db.execute("""INSERT INTO assessment_history(job_id,reason,content_hash,status,match_score,remote_eligible,analysis)
        SELECT id,'legacy',content_hash,status,match_score,remote_eligible,llm_rationale_json
        FROM jobs WHERE status IN ('scored','ready_for_review') AND
        CASE WHEN json_valid(llm_rationale_json) THEN
          json_type(llm_rationale_json,'$.requirements') IS NOT 'array' ELSE 1 END""")
    db.execute("""UPDATE jobs SET status='scored' WHERE status='ready_for_review'
                  AND id IN (SELECT job_id FROM assessment_history WHERE reason='legacy')""")


def calibration(db):
    db.execute("ALTER TABLE ai_calls ADD COLUMN reserved_usd REAL")
    db.execute("ALTER TABLE ai_calls ADD COLUMN opportunity INTEGER")
    db.execute("""CREATE TABLE score_cache(
        cache_key TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        response TEXT NOT NULL, model TEXT, hits INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE calibration_cases(
        dataset TEXT NOT NULL, job_id INTEGER NOT NULL, content_hash TEXT NOT NULL,
        title TEXT NOT NULL, location TEXT, description TEXT NOT NULL, prediction REAL,
        reason TEXT, label INTEGER CHECK(label IN (0,1)), revision INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(dataset,job_id))""")
    db.execute("""CREATE TABLE calibration_sets(
        name TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        context TEXT NOT NULL)""")


def automation(db):
    db.execute("""CREATE TABLE schedules(
        name TEXT PRIMARY KEY, due INTEGER NOT NULL, run_id INTEGER REFERENCES task_runs(id),
        retry INTEGER NOT NULL DEFAULT 0, alert TEXT, result TEXT)""")
    db.execute("""CREATE TABLE interviews(
        digest TEXT PRIMARY KEY, starts TEXT NOT NULL, job_id INTEGER REFERENCES jobs(id))""")


def identities(db):
    sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
    for statement in sql.split("-- Mail identities\n", 1)[1].split("-- End mail identities", 1)[0].split(";"):
        if statement.strip():
            db.execute(statement)


def inbox(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mail_index(
        message_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, account TEXT NOT NULL,
        received_at TEXT NOT NULL, kind TEXT NOT NULL, candidates TEXT NOT NULL,
        external_id TEXT, conversation TEXT NOT NULL, sender TEXT,
        recruiter INTEGER NOT NULL, forwarded INTEGER NOT NULL,
        duplicate_of TEXT REFERENCES mail_index(message_id), dismissed INTEGER DEFAULT 0)""")
    db.execute("CREATE INDEX IF NOT EXISTS mail_external ON mail_index(external_id)")
    db.execute("CREATE INDEX IF NOT EXISTS mail_thread ON mail_index(account,thread_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS mail_people(sender TEXT PRIMARY KEY,
        contact INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE)""")


def cv_reports(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tailored_cv_reports(
        version_id INTEGER PRIMARY KEY REFERENCES cv_versions(id) ON DELETE CASCADE,
        revision TEXT NOT NULL, report TEXT NOT NULL)""")


def ats2(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ats_documents(
        version_id INTEGER PRIMARY KEY REFERENCES tailored_cv_reports(version_id) ON DELETE CASCADE,
        docx BLOB NOT NULL, digest TEXT NOT NULL, packet TEXT NOT NULL,
        reviewer TEXT, critique TEXT, reviewed_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ats_outcomes(
        job_id INTEGER PRIMARY KEY REFERENCES applications(job_id) ON DELETE CASCADE,
        version_id INTEGER NOT NULL REFERENCES ats_documents(version_id) ON DELETE CASCADE,
        format TEXT NOT NULL CHECK(format IN ('pdf','docx')))""")


def migrate(db):
    db.execute("PRAGMA foreign_keys=ON")
    current = db.execute("PRAGMA user_version").fetchone()[0]
    if current > VERSION:
        raise ValueError("La base pertenece a una versión más reciente de Search Chamba")
    if db.execute("PRAGMA journal_mode").fetchone()[0] == "delete":
        db.execute("PRAGMA journal_mode=WAL")
    if current == VERSION:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("PRAGMA user_version").fetchone()[0]
        for version, step in enumerate(
            (bootstrap, compatibility, calibration, automation, identities, inbox, answer_history, cv_versions, cv_reports, ats2), 1
        ):
            if current < version:
                step(db)
                db.execute(f"PRAGMA user_version={version}")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Relaciones inválidas en la base de datos")
