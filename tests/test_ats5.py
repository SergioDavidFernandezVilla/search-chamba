import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend import ats_diagnostics as diagnostics
from backend.pipeline import ats4, ats_documents
from backend.pipeline.ats_keywords import scan


class ATS5Tests(unittest.TestCase):
    def check_terms(self, quote, text):
        return scan({"description": quote}, [dict(quote=quote, kind="mandatory")], text)

    def test_context_and_negation(self):
        q = "Required: Go, Python and Kubernetes."
        self.assertEqual(self.check_terms(q, "Helped teams go live. Python and Kubernetes.")["missing"], ["go"])
        self.assertEqual(self.check_terms(q, "No experience with Go, Python or Kubernetes.")["conceptual"], 0)
        self.assertEqual(self.check_terms(q, "Sin experiencia en Go, pero usé Python y Kubernetes.")["found"], 2)
        self.assertEqual(self.check_terms("Node.js and Python", "Never used Node.js or Python.")["conceptual"], 0)
        self.assertEqual(
            self.check_terms("C, R, Spring, React and REST", "Vitamin C grade R Spring 2020 React to the rest of it")["found"], 0
        )
        self.assertEqual(self.check_terms("C, R, Spring, React and REST", "C, R, Spring, React, REST")["found"], 5)
        self.assertEqual(self.check_terms("C", "C++ C#")["found"], 0)
        self.assertEqual(self.check_terms("C or R", "R")["total"], 1)
        self.assertEqual(self.check_terms(".NET and Python", "Never used .NET or Python")["found"], 0)

    def test_compound(self):
        q = "Python or Go and SQL are required and Docker is optional"
        k = self.check_terms(q, "Go, SQL")
        self.assertEqual((k["found"], k["total"]), (2, 2))
        self.assertEqual(k["terms"][-1]["kind"], "preferred")

    def test_repetition_is_local(self):
        self.assertEqual(self.check_terms("Go", "Go Go Go")["stuffing"], ["go"])
        self.assertEqual(self.check_terms("Go", ("Go " + "implementation " * 55 + "\n") * 6)["stuffing"], [])

    def test_independent_targets_and_pagination(self):
        q = "Python, Go, SQL, Docker"
        kw = self.check_terms(q, "Python, Go, SQL")
        a = dict(keywords=kw, order=True, readability=100, omitted=[], docx_pages=2)
        report = dict(ats=a, requirements=[])
        draft = SimpleNamespace(headline="Python, Go, SQL", summary="", skills=[])
        ats4.analyze(report, draft, {}, {"x": "Python, Go and SQL"}, {"description": q}, [])
        self.assertFalse(a["document_pass"])
        self.assertTrue(a["supported_target"])
        self.assertFalse(a["keyword_target"])
        self.assertEqual(kw["unsupported"], ["docker"])

    def test_missing_engine_vs_conversion_failure(self):
        with patch.dict("os.environ", CHAMBA_SOFFICE="missing-engine.exe"):
            self.assertEqual(ats_documents.paginate_docx(b""), (None, "failed"))

    def test_fit_excludes_unreliable_keyword_samples(self):
        r = dict(
            requirements=[dict(kind="mandatory", category="experience", state="unverified")],
            ats=dict(keywords=dict(low_confidence=True, percent=100)),
        )
        fit = diagnostics.competitiveness(r, 100)
        self.assertTrue(fit["provisional"])
        self.assertNotIn("literal", fit["weights"])
        self.assertEqual(fit["score"], 18)
        self.assertEqual(sum(diagnostics.FIT_WEIGHTS.values()), 100)

    def test_possible_blockers(self):
        flags = diagnostics.screening_flags("Must reside in Mexico. We cannot sponsor visas.")
        self.assertIn("Residencia obligatoria", flags)
        self.assertIn("Sin patrocinio de visa", flags)
        self.assertEqual(diagnostics.screening_flags("We offer visa sponsorship."), [])
