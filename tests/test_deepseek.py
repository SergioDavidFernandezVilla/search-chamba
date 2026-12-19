import json
import os
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from backend.pipeline.scoring import Score, ask
from backend.pipeline.tailor import Plan
from backend.profile import load_profile
from backend.settings import PLACEHOLDER, ROOT, Settings


class DeepSeek(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                LLM_API_KEY="mock-key",
                LLM_BASE_URL="https://api.deepseek.com",
                LLM_MODEL="deepseek-flash",
                LLM_TIMEOUT_SECONDS="60",
                LLM_MAX_TOKENS="4096",
                LLM_REASONING_EFFORT_SCORING="low",
                LLM_REASONING_EFFORT_TAILOR="high",
            )
        )
        self.profile = load_profile()
        self.requests = []
        self.score = dict(
            remote_eligible="confirmed",
            geo_evidence="Mexico",
            track="backend_fullstack",
            core_stack_match=35,
            domain_and_systems_match=20,
            seniority_and_scope_fit=15,
            nice_to_have_and_bonus=12,
            matched_requirements=["Go"],
            missing_critical_requirements=[],
            red_flags=[],
            requirements=[dict(name="Go", kind="preferred", status="unknown", quote="Go", evidence_ids=[], explanation="Sin verificar")],
        )
        self.responses = [json.dumps(self.score)]
        self.finish = "stop"

    def reply(self, request):
        self.assertEqual(str(request.url), "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer mock-key")
        self.assertEqual(request.extensions["timeout"]["read"], 60)
        body = json.loads(request.content)
        self.requests.append(body)
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["max_tokens"], 4096)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertIn("JSON Schema", body["messages"][0]["content"])
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": self.finish, "message": {"content": self.responses.pop(0), "reasoning_content": "ignore"}}]
            },
        )

    async def call(self, schema=Score):
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.reply)) as client:
            return await ask(client, schema, "Test", {}, self.profile, [] if schema is Plan else None)

    async def test_efforts(self):
        await self.call()
        self.responses.append(json.dumps(dict(experiences=[], projects=[], bullets=[], skills=[], answers=[])))
        await self.call(Plan)
        self.assertEqual([b["reasoning_effort"] for b in self.requests], ["low", "high"])
        self.assertEqual(self.requests[0]["thinking"], {"type": "enabled"})

    async def test_disabled_retry(self):
        os.environ["LLM_REASONING_EFFORT_SCORING"] = "none"
        self.responses.insert(0, "   ")
        self.assertEqual((await self.call()).match_score, 82)
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn("reasoning_effort", self.requests[0])
        self.assertEqual(self.requests[0]["thinking"], {"type": "disabled"})

    async def test_bad_json(self):
        self.responses = ["{}", " ", " "]
        with self.assertRaisesRegex(ValueError, "incompatible"):
            await self.call()
        with self.assertRaisesRegex(ValueError, "vacía"):
            await self.call()
        self.assertEqual(len(self.requests), 3)

    async def test_length(self):
        self.finish = "length"
        with self.assertRaisesRegex(ValueError, "LLM_MAX_TOKENS"):
            await self.call()

    async def test_key(self):
        os.environ["LLM_API_KEY"] = PLACEHOLDER
        with self.assertRaisesRegex(ValueError, "LLM_API_KEY"):
            await self.call()
        self.assertFalse(self.requests)

    def test_settings(self):
        self.assertEqual(Settings(database_path="test.db").database_path, ROOT / "test.db")
        self.assertNotIn("mock-key", repr(Settings()))
        with self.assertRaises(ValidationError):
            Settings(llm_reasoning_effort_scoring="medium")
