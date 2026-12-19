import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from backend import preferences
from backend.settings import Settings, apply_preferences


class PreferencesTest(unittest.TestCase):
    def test_isolation_and_conflicts(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = Settings(_env_file=None, database_path=Path(folder) / "demo.db", llm_api_key="sensitive")
            initial = preferences.current(cfg)
            new = initial.model_copy(update={"visible_score": 42, "llm_daily_usd": 0.2, "llm_max_tokens": 8192})
            old = preferences.revision(initial)
            self.assertTrue(preferences.save(cfg, new, old))
            self.assertFalse(preferences.save(cfg, initial, old))
            self.assertEqual(apply_preferences(cfg).visible_score, 42)
            self.assertEqual(apply_preferences(cfg).llm_daily_usd, 0.2)
            self.assertEqual(apply_preferences(cfg).llm_max_tokens, 8192)
            self.assertNotIn("sensitive", preferences.path(cfg).read_text())
            for invalid in ({"llm_api_key": "new"}, {"visible_score": -1}, {"automation_enabled": 1}):
                with self.assertRaises(ValidationError):
                    preferences.Preferences.model_validate({**new.model_dump(), **invalid})
