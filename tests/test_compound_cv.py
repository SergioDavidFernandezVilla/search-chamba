from types import SimpleNamespace
from unittest import TestCase

from backend.pipeline.cv_quality import incomplete


class CompoundCV(TestCase):
    def test_and_or(self):
        bullet = SimpleNamespace(id="a", text="Built Python services", verified=True)
        profile = SimpleNamespace(experiences=[], projects=[SimpleNamespace(bullets=[bullet])], education="")
        for name, missing in [("Python and PostgreSQL", True), ("Python or PostgreSQL", False)]:
            row = dict(name=name, quote=name, kind="mandatory", status="met", evidence_ids=["a", "b"], explanation="", quote_verified=True)
            self.assertEqual(bool(incomplete([row], profile, {"a"})), missing)

    def test_hybrid_retains_unfinished_pair(self):
        from backend.mcp_cv import remaining_evidence

        profile = SimpleNamespace(experiences=[], projects=[], education="")
        name = "Python and PostgreSQL"
        row = dict(name=name, quote=name, kind="mandatory", status="met", evidence_ids=["a", "b"], explanation="", quote_verified=True)
        self.assertTrue(remaining_evidence([row], {"a": "Python"}, profile))
        self.assertFalse(remaining_evidence([row], {"a": "Python", "b": "PostgreSQL"}, profile))
