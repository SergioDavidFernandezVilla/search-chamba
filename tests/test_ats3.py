import json
import unittest
from pathlib import Path

from backend.mcp_cv import validate_wording
from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.ats_keywords import scan
from backend.pipeline.ats_structure import extract


class ATS3(unittest.TestCase):
    def test_partial_requirement(self):
        for name, fact in [
            ("PostgreSQL backups and failover", "Created a PostgreSQL sandbox."),
            ("Go or Python for automation", "Built a Go API."),
            ("SQL and data modelling", "Tested SQL queries."),
            ("OAuth and SAML", "Integrated OAuth."),
            ("Go (Gin)", "Built an API with Go."),
        ]:
            req = Requirement(name=name, quote=name, kind="mandatory", status="met", evidence_ids=["x"], explanation="")
            self.assertEqual(audit([req], [name], {"x": fact})[0]["status"], "unknown", name)

    def test_acceptance(self):
        cases = json.loads(Path(__file__).with_name("ats3_validation.json").read_text(encoding="utf8"))
        for expected, pairs in cases.items():
            for name, text in pairs:
                with self.subTest(name=name, text=text):
                    req = Requirement(name=name, quote=name, kind="mandatory", status="met", evidence_ids=["x"], explanation="")
                    actual = audit([req], [name], {"x": text})[0]
                    self.assertEqual(actual["status"] == "met", expected == "positive")

    def test_scope(self):
        facts = {"a": "Developed a Go service.", "b": "Built an analytics dashboard in React."}
        for s in (
            "Owned the entire roadmap for a Go service.",
            "Delivered a React and Go product.",
            "Built a Go service for international banking clients.",
            "Used ClickHouse for a Go service.",
        ):
            with self.assertRaises(LookupError):
                validate_wording(s, facts)
        validate_wording("Developed a Go service. Built a dashboard in React.", facts)

    def test_keywords(self):
        q = "Rust, Go, C++, or Python"
        result = scan({"description": q}, [dict(kind="mandatory", quote=q)], "C++20")
        self.assertEqual((result["total"], result["found"]), (1, 1))
        self.assertTrue(result["low_confidence"])

    def test_independent_reader(self):
        parsed = extract("EXPERIENCE\nAcme | Engineer | 2020 - 2024\nMaintained the API.\nLab | Manager | 2024 - Present\nLed a team.")
        self.assertEqual(parsed["roles"][0]["content"], ["Maintained the API."])
        self.assertEqual(parsed["roles"][1]["company"], "Lab")
