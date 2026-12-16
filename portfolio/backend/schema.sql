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
