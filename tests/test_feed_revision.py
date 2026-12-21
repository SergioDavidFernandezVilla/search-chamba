import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from backend.history import VERSION
from backend.ingest import sync
from backend.poll import database
from backend.queue_rank import queue_rank


class FeedRevision(IsolatedAsyncioTestCase):
    async def test_stale_feed(self):
        folder = self.enterContext(TemporaryDirectory())
        db = database(Path(folder) / "test.db")
        self.addCleanup(db.close)
        db.execute("INSERT INTO companies(id,name,ats,board_token,active) VALUES(1,'Dropbox','wwr','dropbox',1)")
        db.execute(
            """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,content_hash,first_seen_at)
            VALUES(42,1,'x','Developer','Mexico','https://example.org/x','Python','abc','2024-01-01')"""
        )
        with patch("backend.ats.feeds.gather", return_value=[]):
            await sync(db, None)
        self.assertEqual(db.execute("SELECT job_id,state FROM vacancy_checks").fetchone(), (42, "unknown"))

    def test_revision_invalidates_rank(self):
        raw = json.dumps(
            dict(algorithm=VERSION, profile_revision="old", requirements=[dict(name="Python", kind="mandatory", status="met")])
        )
        args = (90, "confirmed", None, None, raw, "scored", datetime.now(UTC), 75)
        self.assertEqual(queue_rank(*args, "old")[1], "clear")
        self.assertEqual(queue_rank(*args, "new"), (None, "review"))

    def test_stale_score_does_not_consume_limit(self):
        from backend.pipeline.__main__ import batch

        folder = self.enterContext(TemporaryDirectory())
        db = database(Path(folder) / "test.db")
        self.addCleanup(db.close)
        db.execute("INSERT INTO companies VALUES(1,'Acme','lever','acme',1,NULL)")
        for key, revision in [(1, "current"), (2, "old")]:
            raw = json.dumps(
                dict(
                    requirements=[dict(name="Python", kind="mandatory", status="met")],
                    decision="clear",
                    algorithm=VERSION,
                    profile_revision=revision,
                )
            )
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,url,description,content_hash,first_seen_at,
                status,match_score,remote_eligible,llm_rationale_json)
                VALUES(?,1,?,'Developer',?,'Python','abc',?,'scored',90,'confirmed',?)""",
                (key, str(key), f"https://example.org/{key}", f"2026-01-0{key}", raw),
            )
        self.assertEqual([row[0] for row in batch(db, "current", 75, 1, False)], [1])
