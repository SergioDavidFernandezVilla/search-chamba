"""Shared bookmarks for the dashboard and local MCP, including pre-existing databases."""


def available(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='mcp_saved_jobs'").fetchone())


def set_saved(db, job_id, saved):
    if saved:
        db.execute("""CREATE TABLE IF NOT EXISTS mcp_saved_jobs(
            job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
            saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        cursor = db.execute("INSERT OR IGNORE INTO mcp_saved_jobs(job_id) VALUES(?)", (job_id,))
    elif available(db):
        cursor = db.execute("DELETE FROM mcp_saved_jobs WHERE job_id=?", (job_id,))
    else:
        return False
    return bool(cursor.rowcount)
