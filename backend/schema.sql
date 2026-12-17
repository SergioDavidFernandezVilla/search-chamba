PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS companies(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, ats TEXT NOT NULL,
 board_token TEXT NOT NULL, active INTEGER NOT NULL, last_poll_at TEXT,
 UNIQUE(ats, board_token)
);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL REFERENCES companies(id),
 external_id TEXT NOT NULL, title TEXT NOT NULL, location TEXT, url TEXT NOT NULL,
 description TEXT NOT NULL, content_hash TEXT NOT NULL, published_at TEXT,
 first_seen_at TEXT NOT NULL, remote_eligible TEXT, duplicate_of INTEGER REFERENCES jobs(id),
 match_score INTEGER CHECK(match_score BETWEEN 0 AND 100),
 llm_rationale_json TEXT, status TEXT NOT NULL DEFAULT 'new'
 CHECK(status IN ('new','rejected_filter','scored','ready_for_review','submitted','skipped')),
 UNIQUE(company_id,external_id)
);
CREATE INDEX IF NOT EXISTS queue ON jobs(status,match_score);
CREATE TABLE IF NOT EXISTS applications(
 id INTEGER PRIMARY KEY, job_id INTEGER UNIQUE NOT NULL REFERENCES jobs(id),
 selected_bullets_json TEXT, drafted_answers_json TEXT, resume_pdf_path TEXT,
 submitted_at TEXT, notes TEXT
);

CREATE TABLE IF NOT EXISTS application_events(
 id INTEGER PRIMARY KEY,
 job_id INTEGER NOT NULL REFERENCES applications(job_id) ON DELETE CASCADE,
 recorded_at TEXT NOT NULL,
 stage TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT '',
 reason TEXT NOT NULL DEFAULT '',
 next_action TEXT NOT NULL DEFAULT '',
 due TEXT
);
CREATE INDEX IF NOT EXISTS application_history ON application_events(job_id,id);

CREATE TABLE IF NOT EXISTS application_features(
 job_id INTEGER PRIMARY KEY REFERENCES applications(job_id) ON DELETE CASCADE,
 track TEXT, ats TEXT, score INTEGER
);

CREATE TABLE IF NOT EXISTS submission_snapshots(
 job_id INTEGER PRIMARY KEY REFERENCES applications(job_id) ON DELETE CASCADE,
 captured_at TEXT NOT NULL, snapshot_json TEXT NOT NULL,
 pdf_sha256 TEXT, pdf_bytes BLOB
);
CREATE TRIGGER IF NOT EXISTS freeze_submission BEFORE UPDATE ON submission_snapshots
BEGIN SELECT RAISE(ABORT,'Submission snapshots are read-only'); END;
CREATE TABLE IF NOT EXISTS requirement_reviews(
 id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id),
 content_hash TEXT NOT NULL, requirement_index INTEGER NOT NULL,
 name TEXT NOT NULL, previous_status TEXT NOT NULL, decision TEXT NOT NULL,
 evidence_id TEXT, reason TEXT NOT NULL, reviewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vacancy_checks(
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 state TEXT NOT NULL CHECK(state IN ('active','unknown','unavailable','closed','expired')),
 checked_at TEXT NOT NULL, last_seen TEXT, first_missing TEXT, closed_at TEXT, cause TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discard_audit(
 id INTEGER PRIMARY KEY,job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 content_hash TEXT NOT NULL, reason TEXT NOT NULL, action TEXT NOT NULL,
 recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS discard_by_job ON discard_audit(job_id,id);
CREATE TABLE IF NOT EXISTS filter_exceptions(
 job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 content_hash TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(job_id,content_hash,reason)
);
CREATE TRIGGER IF NOT EXISTS audit_filter AFTER UPDATE OF status,llm_rationale_json ON jobs
WHEN NEW.status='rejected_filter' AND (OLD.status<>NEW.status OR
 OLD.llm_rationale_json IS NOT NEW.llm_rationale_json OR OLD.content_hash<>NEW.content_hash)
BEGIN
 INSERT INTO discard_audit(job_id,content_hash,reason,action)
 VALUES(NEW.id,NEW.content_hash,coalesce(json_extract(NEW.llm_rationale_json,'$.reason'),
 json_extract(NEW.llm_rationale_json,'$.summary'),'unknown'),'filtered');
END;
CREATE TRIGGER IF NOT EXISTS expire_filter_exceptions AFTER UPDATE OF content_hash ON jobs
WHEN OLD.content_hash<>NEW.content_hash
BEGIN
 DELETE FROM filter_exceptions WHERE job_id=NEW.id;
END;

CREATE TABLE IF NOT EXISTS contacts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 alias TEXT NOT NULL, company TEXT NOT NULL, role TEXT NOT NULL, kind TEXT NOT NULL,
 next_action TEXT NOT NULL, due TEXT, revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS contact_events(
 id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
 job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
 kind TEXT NOT NULL, note TEXT NOT NULL, recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS contact_timeline ON contact_events(contact_id,id);
CREATE TABLE IF NOT EXISTS job_channels(
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 channel TEXT NOT NULL, contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
 referral TEXT NOT NULL, revision INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS contact_jobs ON job_channels(contact_id);

CREATE TABLE IF NOT EXISTS form_inventory (
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 content_hash TEXT NOT NULL,
 questions_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS public_projects (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_selections (
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 ids TEXT NOT NULL,
 binding TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submission_strategy (
 job_id INTEGER PRIMARY KEY REFERENCES applications(job_id) ON DELETE CASCADE,
 channel TEXT, referral TEXT, narrative TEXT, projects TEXT, answers TEXT, timing TEXT
);
CREATE TRIGGER IF NOT EXISTS freeze_strategy BEFORE UPDATE ON submission_strategy
BEGIN SELECT RAISE(ABORT,'Submission strategy is immutable'); END;

CREATE TABLE IF NOT EXISTS task_runs(
 id INTEGER PRIMARY KEY,
 kind TEXT NOT NULL,
 job_id INTEGER,
 started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 finished_at TEXT,
 status TEXT NOT NULL DEFAULT 'running',
 error TEXT,
 logs TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS ai_calls(
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 job_id INTEGER, operation TEXT NOT NULL, purpose TEXT NOT NULL,
 provider TEXT NOT NULL, model TEXT NOT NULL, resolved_model TEXT,
 prompt_version TEXT NOT NULL, algorithm TEXT NOT NULL, attempt INTEGER NOT NULL,
 latency_ms INTEGER NOT NULL, outcome TEXT NOT NULL, http_status INTEGER,
 input_tokens INTEGER, output_tokens INTEGER, cached_tokens INTEGER, estimated_usd REAL
);
CREATE INDEX IF NOT EXISTS ai_calls_date ON ai_calls(created_at);

CREATE TABLE IF NOT EXISTS mail_suggestions(
 message_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL,
 job_id INTEGER NOT NULL REFERENCES applications(job_id) ON DELETE CASCADE,
 received_at TEXT NOT NULL, kind TEXT NOT NULL, revision INTEGER NOT NULL,
 resolution TEXT CHECK(resolution IN ('accepted','dismissed'))
);
CREATE INDEX IF NOT EXISTS pending_mail ON mail_suggestions(resolution,received_at);

CREATE TABLE IF NOT EXISTS mail_checked(
 digest TEXT PRIMARY KEY, checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Mail identities
CREATE TABLE IF NOT EXISTS mail_accounts(
        account TEXT PRIMARY KEY, provider TEXT NOT NULL DEFAULT 'gmail',
        email TEXT UNIQUE COLLATE NOCASE, enabled INTEGER NOT NULL DEFAULT 1,
        checked TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS mail_aliases(
        email TEXT PRIMARY KEY COLLATE NOCASE, account TEXT NOT NULL REFERENCES mail_accounts(account),
        kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mail_choices(
        job INTEGER NOT NULL, purpose TEXT NOT NULL, email TEXT NOT NULL,
        PRIMARY KEY(job,purpose));
INSERT OR IGNORE INTO mail_accounts(account) VALUES('primary');
-- End mail identities

-- Answer history
CREATE TABLE IF NOT EXISTS answer_history(
 id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, answer_json TEXT NOT NULL,
 UNIQUE(job_id,answer_json)
);
CREATE TRIGGER IF NOT EXISTS archive_reviewed_answers
BEFORE UPDATE OF drafted_answers_json ON applications
WHEN OLD.submitted_at IS NULL AND OLD.drafted_answers_json IS NOT NULL
 AND NEW.drafted_answers_json IS NOT OLD.drafted_answers_json
BEGIN
 INSERT INTO answer_history(job_id,answer_json)
 SELECT OLD.job_id, prior.value FROM json_each(OLD.drafted_answers_json) prior
 WHERE json_extract(prior.value,'$.reviewed')=1
 AND NOT EXISTS (SELECT 1 FROM json_each(NEW.drafted_answers_json) current
                 WHERE current.value=prior.value)
 ON CONFLICT(job_id,answer_json) DO NOTHING;
END;

-- CV versions
CREATE TABLE IF NOT EXISTS cv_versions(
 id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, content_hash TEXT NOT NULL,
 track TEXT, pdf_sha256 TEXT NOT NULL, pdf_bytes BLOB NOT NULL,
 UNIQUE(job_id,content_hash,pdf_sha256)
);
CREATE INDEX IF NOT EXISTS job_versions ON cv_versions(job_id,id DESC);
CREATE INDEX IF NOT EXISTS jobs_status_score ON jobs(status,match_score,remote_eligible);
