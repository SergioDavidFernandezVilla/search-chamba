import unittest
from types import SimpleNamespace

from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.transfer import analogies


def pending(label, **kwargs):
    return dict({"kind": "mandatory", "status": "unknown", "name": label, "quote": label, "quote_verified": True}, **kwargs)


class TransferTests(unittest.TestCase):
    def test_context(self):
        rows = [
            pending("Concurrent systems"),
            pending("Asynchronous communication"),
            pending("Cloud security engineer"),
            pending("Application security"),
            pending("Communication skills"),
            pending("Mentoring"),
            pending("BM25"),
        ]
        facts = {"a": "Built thread pool workers.", "b": "Built OAuth and RBAC.", "c": "Used FAISS."}
        matches = analogies(rows, facts)
        self.assertEqual([(x["index"], x["evidence_ids"]) for x in matches], [(0, ["a"]), (3, ["b"]), (6, ["c"])])
        self.assertTrue(all(x["status"] == "unknown" for x in rows))

    def test_boundary(self):
        rows = [
            pending("Billing", **fields)
            for fields in (
                {"quote_verified": False},
                {"status": "missing"},
                {"kind": "contract"},
                {"status": "met"},
                {"quote": "No billing required."},
                {"quote": "SQL"},
            )
        ]
        self.assertEqual(analogies(rows, {"a": "Implemented Stripe webhooks."}), [])
        self.assertEqual(analogies([pending("Billing")], {"a": "Never used Stripe webhooks."}), [])

    def test_nonliteral(self):
        profile = SimpleNamespace(education="Licenciatura en Informática", experiences=[])

        def check(q, name, facts):
            r = Requirement(name=name, kind="mandatory", quote=q, evidence_ids=[], status="unknown", explanation="")
            return audit([r], [q], facts, profile)[0]

        q = "Experiencia con bases de datos SQL, particularmente PostgreSQL, y bases de datos NoSQL"
        self.assertEqual(check(q, "NoSQL", {"a": "Used PostgreSQL."})["status"], "unknown")
        self.assertEqual(check(q, "NoSQL", {"a": "Used PostgreSQL.", "b": "Built MongoDB queries."})["status"], "equivalent")
        q = "Experience with relational databases (e.g., MS SQL Server)"
        self.assertEqual(check(q, "Relational databases", {"a": "Built SQLite tools."})["status"], "equivalent")
        self.assertEqual(check(q, "MS SQL Server", {"a": "Built SQLite tools."})["status"], "unknown")
        q = "Formación Ingeniería Informática, Ingeniería de Sistemas, Ingeniería Electrónica, o afín."
        self.assertEqual(check(q, q, {})["status"], "equivalent")
        self.assertEqual(check(q.replace(", o afín", ""), q, {})["status"], "unknown")
