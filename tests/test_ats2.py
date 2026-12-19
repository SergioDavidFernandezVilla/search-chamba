import json
import sqlite3
import unittest
from contextlib import closing
from io import BytesIO

from docx import Document

from backend import ats_diagnostics as diagnostics
from backend import migrations
from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.ats_documents import inspect, word
from backend.pipeline.ats_keywords import scan


class ATS2(unittest.TestCase):
    def test_reader_order_and_unicode(self):
        rows = [("name", "Sánchez"), ("education", "Informática"), ("achievement", "Built queues")]
        content = word(rows)
        text = "\n".join(p.text for p in Document(BytesIO(content)).paragraphs)
        self.assertEqual(inspect(rows, text)["percent"], 100)
        self.assertFalse(inspect(rows[::-1], text)["order"])
        self.assertFalse(inspect(rows, text + "\ufffd")["encoding"])

    def test_keywords_must_be_quoted(self):
        q = "Experience in ClickHouse"
        item = Requirement(
            name="ClickHouse",
            quote=q,
            kind="mandatory",
            status="unknown",
            evidence_ids=[],
            explanation="Pending",
            keywords=["ClickHouse", "Invented", "House"],
        )
        result = audit([item], [q], {})
        self.assertEqual(result[0]["keywords"], ["ClickHouse"])
        self.assertEqual(scan({"description": q}, result, "ClickHouse")["percent"], 100)

    def test_screening_without_answers(self):
        with closing(sqlite3.connect(":memory:")) as db:
            migrations.migrate(db)
            form = diagnostics.PublicForm(host="jobs.lever.co", questions=[dict(label="Need sponsorship?", required=True)])
            report = diagnostics.screening(db, dict(url="https://himalayas.app/job", id=4, content_hash="x"), dict(requirements=[]), form)
            self.assertEqual(report["provider"], "Lever")
            self.assertEqual(report["risks"], ["Permiso de trabajo"])
            self.assertNotIn("sponsorship", json.dumps(report))
            self.assertIsNone(diagnostics.destination("https://lever.co.example.com/jobs")[0])
            self.assertEqual(diagnostics.outcomes(db)["groups"], [])

    def test_historical_cohort(self):
        with closing(sqlite3.connect(":memory:")) as db:
            migrations.migrate(db)
            db.execute("INSERT INTO companies VALUES(1,'Test','lever','demo',1,NULL)")
            db.execute("""INSERT INTO jobs(company_id,external_id,title,description,url,content_hash,first_seen_at,status)
                        VALUES(1,'a','Dev','','url','x','2020-01-01','submitted')""")
            db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(1,'2020-01-01')")
            db.execute("INSERT INTO application_events(job_id,recorded_at,stage) VALUES(1,'2020-01-02','screen')")
            db.execute("""INSERT INTO cv_versions(job_id,content_hash,pdf_sha256,pdf_bytes)
                       VALUES(1,'x','abc',X'01')""")
            data = json.dumps(dict(screening=dict(provider="Lever"), diagnosis=dict(quality=82)))
            db.execute("INSERT INTO tailored_cv_reports VALUES(1,'x',?)", (data,))
            db.execute("INSERT INTO ats_documents(version_id,docx,digest,packet) VALUES(1,X'01','x','{}')")
            db.execute("INSERT INTO ats_outcomes VALUES(1,1,'pdf')")
            group = diagnostics.outcomes(db)["groups"][0]
            self.assertEqual(group["interviews"], 1)
            self.assertEqual(group["response_hours"], 24)
            self.assertIsNone(group["interval"])
            self.assertEqual(diagnostics.outcomes(db)["calibration"], [])
            data = json.dumps(
                dict(screening=dict(provider="Lever"), diagnosis=dict(version=5, quality=82, fit=dict(score=76, provisional=False)))
            )
            db.execute("UPDATE tailored_cv_reports SET report=?", (data,))
            db.execute("INSERT INTO application_events(job_id,recorded_at,stage) VALUES(1,'2020-01-03','rejected')")
            band = diagnostics.outcomes(db)["calibration"][0]
            self.assertEqual((band["band"], band["n"], band["interviews"], band["rejected"]), ("70–79", 1, 1, 1))
            self.assertIsNone(band["rate"])
