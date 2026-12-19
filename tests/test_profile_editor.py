import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from backend import profile_editor as editor
from backend.settings import ROOT, Settings


class Editor(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "person.yaml"
        self.path.write_bytes((ROOT / "config/master_profile.example.yaml").read_bytes())
        self.enterContext(
            patch.object(editor, "settings", Settings(_env_file=None, database_path=folder / "test.db", master_profile_path=self.path))
        )

    def test_history_and_conflict(self):
        original = self.path.read_bytes()
        initial = editor.view()
        profile = initial["profile"]
        self.assertNotIn("answers", profile)
        self.assertNotIn("common_answers", profile)
        profile["summary"] = "Test summary"
        profile["languages"] = {"Español": "Nativo"}
        result = editor.save(initial["revision"], profile)
        self.assertEqual(editor.parse(self.path.read_bytes()).answers["languages"], "Español (Nativo)")
        with self.assertRaises(HTTPException) as conflict:
            editor.save(initial["revision"], profile)
        self.assertEqual(conflict.exception.status_code, 409)
        (version,) = result["versions"]
        self.assertEqual((editor.history() / (version + ".yaml")).read_bytes(), original)
        prev = editor.preview_version(version)
        self.assertNotEqual(prev["profile"]["summary"], profile["summary"])
        self.assertEqual(prev["revision"], result["revision"])
        with self.assertRaises(HTTPException):
            editor.preview_version("../person")

    def test_new_identity_for_changed_claim(self):
        initial = editor.view()
        profile = initial["profile"]
        b = profile["experiences"][0]["bullets"][0]
        old = b["id"]
        b.update(text="Changed wording", verified=False)
        result = editor.save(initial["revision"], profile)
        saved = result["profile"]["experiences"][0]["bullets"][0]
        self.assertNotEqual(saved["id"], old)
        self.assertFalse(saved["verified"])
        self.assertTrue(any(saved["id"] in w for w in result["warnings"]))

    def test_reject_invalid(self):
        data = editor.view()
        original = self.path.read_bytes()
        data["profile"]["links"]["github"] = "javascript:bad"
        with self.assertRaises(HTTPException):
            editor.save(data["revision"], data["profile"])
        self.assertEqual(original, self.path.read_bytes())
        with self.assertRaises(HTTPException):
            editor.pdf_preview(b"hello")

    async def test_public_only(self):
        def respond(req):
            self.assertEqual(str(req.url), "https://api.github.com/repos/example/tools")
            self.assertNotIn("authorization", req.headers)
            return httpx.Response(200, json={"private": False, "language": "Go", "description": "A tool"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            for url in ("https://local.invalid/x/y", "owner/..", "a/b?token=demo"):
                with self.assertRaises(HTTPException):
                    await editor.github(url, client)
            result = await editor.github("https://github.com/example/tools", client)
            self.assertEqual(result["language"], "Go")
            self.assertNotIn("verified", result)

    def test_parse(self):
        with patch.object(editor, "PdfReader") as mock:
            mock.return_value.is_encrypted = False
            page = mock.return_value.pages.__getitem__.return_value
            page.extract_text.return_value = (
                "SUMMARY\nBuild things\nTECHNICAL SKILLS\nData: SQL, Go (a, b)\nEXPERIENCE\n• Tested things.\nEDUCATION & LANGUAGES\nDegree"
            )
            mock.return_value.pages = [page]
            result = editor.pdf_preview(b"%PDF-test")
            self.assertEqual(result["summary"], "Build things")
            self.assertEqual(result["skills"][0]["items"], ["SQL", "Go (a, b)"])
            self.assertEqual(result["bullets"], ["Tested things."])
