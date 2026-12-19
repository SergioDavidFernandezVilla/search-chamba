import unittest
from datetime import date
from types import SimpleNamespace as Obj

from backend.pipeline.assessment import Requirement, audit
from backend.pipeline.assistant_cv import coverage
from backend.pipeline.profile_evidence import interval


def role(key, dates):
    return Obj(dates=dates, role="Software Engineer", bullets=[Obj(id=key, verified=True)])


class ProfileEvidence(unittest.TestCase):
    def setUp(self):
        self.profile = Obj(
            education="Licenciatura en Informática", experiences=[role("a", "Dec 2020 – May 2023"), role("b", "ene 2023 - dic 2023")]
        )
        self.facts = {"a": "Delivered client web applications.", "b": "Developed a web editor."}

    def check(self, quote, expected):
        req = Requirement(name=quote, quote=quote, kind="mandatory", status="unknown", evidence_ids=[], explanation="")
        row = audit([req], [quote], self.facts, self.profile)[0]
        self.assertEqual(row["status"], expected, row)
        self.assertEqual(audit([req], ["unrelated"], self.facts, self.profile)[0]["status"], "unknown")
        return row

    def test_education(self):
        q = "B.S. in Computer Science or a related field"
        self.check(q, "equivalent")
        self.check("B.S. in Computer Science", "unknown")
        self.check(q + " with a 3.5 GPA", "unknown")
        self.check("M.S. in Computer Science", "unknown")
        self.profile.education += " en curso"
        self.check(q, "unknown")

    def test_experience(self):
        q = "0-8 years of industry experience as a Software Engineer building user-facing web applications"
        self.assertIn("36 meses", self.check(q, "met")["explanation"])
        self.check("4+ years of web development", "unknown")
        self.check("0-2 years of web development", "unknown")
        self.check("3 years of React", "unknown")
        self.assertEqual(len(interval("May 2025 – Present", date(2026, 5, 1))), 12)
        self.assertIsNone(interval("Dec 2026 – Present", date(2026, 5, 1)))
        self.assertIsNone(interval("2020 - 2025", date.today()))

    def test_degree_options(self):
        self.check("Bachelor’s or Master’s degree in Computer Science or related field", "equivalent")
        self.check("Undergraduate or graduate degree in Computer Science or a related field", "equivalent")
        self.check("Master’s degree in Computer Science or related field", "unknown")
        self.check("Bachelor’s and Master’s degree in Computer Science or related field", "unknown")

    def test_software_tenure(self):
        self.check("Al menos 3 años de experiencia profesional en desarrollo de software", "met")
        self.check("3+ years of professional experience in software development", "met")
        self.check("3+ years of professional experience in software development in fintech", "unknown")

    def test_combination(self):
        quote = "You have 3+ years experience in full-stack development with some combination of Python, Django, React, React Native, iOS and Android development."
        self.facts.update(a="Developed React UI.", b="Developed Python backend.")
        self.check(quote, "unknown")
        self.facts["a"] = "Developed React UI and Go backend."
        self.facts["b"] = "Built a React frontend and Go backend."
        self.check(quote, "unknown")
        self.facts["project"] = "Built a FastAPI service."
        row = self.check(quote, "equivalent")
        self.assertIn("36 meses", row["explanation"])
        self.check(quote.replace("3+", "4+"), "unknown")
        self.check(quote.replace("some combination of ", ""), "unknown")
        self.check(quote.replace("development.", "development in production."), "unknown")
        self.check("3 years of Python", "unknown")
        del self.facts["project"]
        self.check(quote, "unknown")

    def test_interpersonal(self):
        q = "Excellent written and verbal communication skills"
        team = "Collaborate with cross-functional teams"
        self.check(team, "unknown")
        self.check(q, "unknown")
        self.facts["b"] = "Wrote code and presented demos."
        self.check(q, "unknown")
        self.facts["a"] = "Authored technical guides and partnered with designers."
        self.check(team, "met")
        req = self.check(q, "met")
        report = coverage(
            {"title": q}, [req], {"a": (self.facts["a"], None), "b": (self.facts["b"], self.facts["b"])}, self.profile, self.profile
        )
        self.assertEqual(report["requirements"][0]["state"], "omitted")
        self.facts["a"] = "Never collaborated with designers."
        self.check(team, "unknown")
