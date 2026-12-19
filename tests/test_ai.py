import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from backend import ai_usage, calibration, evaluation
from backend.pipeline.scoring import Score, ask, score
from backend.poll import database
from backend.profile import load_profile
from backend.settings import Settings


class Evaluation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root / "evaluation"
        self.db = database(root / "test.db")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("INSERT INTO companies VALUES(1,'A','lever','a',1,NULL)")
        with self.db:
            self.db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at,match_score,location) VALUES(1,?,'Backend','url','Go',?,'now',?,'Mexico')""",
                [("a", "a", 81), ("b", "b", 65)],
            )
        evaluation.sample(self.db, self.root, 2)
        evaluation.dump(self.root / "labels.json", {"1": dict(fit=True, source="human"), "2": dict(fit=False, source="assistant")})
        self.cfg = Settings(
            llm_base_url="https://api.deepseek.com",
            llm_api_key="example-secret",
            llm_model="a",
            llm_input_usd_per_million=2,
            llm_cached_usd_per_million=1,
            llm_output_usd_per_million=4,
        )
        self.profile = load_profile()

    def test_frozen_labels(self):
        with self.db:
            self.db.execute("UPDATE jobs SET status='rejected_filter',remote_eligible='uncertain' WHERE id=1")
        with patch.object(evaluation, "folder", return_value=self.root):
            name = calibration.snapshot(self.db, "prefilter", "Filtro")
            other = calibration.snapshot(self.db, "eligibility", "Geo")
            rank = calibration.snapshot(self.db, "ranking", "Hoy", [2, 1])
            calibration.annotate(self.db, name, 1, True, 0)
            with self.assertRaises(HTTPException):
                calibration.annotate(self.db, name, 1, False, 0)
            self.assertEqual(calibration.dashboard(self.db, name, None)["metrics"]["fn"], [1])
            self.assertEqual(calibration.dashboard(self.db, other, None)["metrics"]["n"], 0)
            calibration.annotate(self.db, rank, 1, True, 0)
            self.assertIsNone(calibration.dashboard(self.db, rank, 0)["metrics"]["ndcg_at_10"])
            calibration.annotate(self.db, rank, 2, False, 0)
            self.assertAlmostEqual(calibration.dashboard(self.db, rank, 0)["metrics"]["ndcg_at_10"], 0.63092975)
            calibration.annotate(self.db, "technical", 2, True, 0)
            self.assertEqual(evaluation.report(self.root, 75, True)["human"], 2)

    def test_independent_validation(self):
        with self.db:
            self.db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at,match_score,remote_eligible) VALUES(1,?,'Backend','url','Go',?,'now',78,'likely')""",
                [("c", "c"), ("d", "d")],
            )
        with patch.object(evaluation, "folder", return_value=self.root):
            name = calibration.snapshot(self.db, "validation", "Blind")
            self.assertEqual(calibration.reserved(self.db), {"c", "d"})
            with self.assertRaises(HTTPException):
                calibration.snapshot(self.db, "validation", "again")
            other = calibration.snapshot(self.db, "prefilter", "audit")
            self.assertEqual(calibration.dashboard(self.db, other, None)["total"], 2)
            calibration.annotate(self.db, name, 3, True, 0)
            report = calibration.dashboard(self.db, name, None)
            self.assertEqual(report["coverage"], 0.5)
            self.assertEqual(report["acceptance"], "Faltan etiquetas")
            self.assertEqual(report["case"]["id"], 4)
            self.assertNotIn("prediction", report["case"])

    def test_strata_and_gates(self):
        rows = [(1, i) for i in range(80)] + [(2, 100), (3, 101)]
        self.assertEqual(calibration.stratified(rows, 4), [0, 100, 101, 1])
        m = dict(n=40, tp=0, fp=[], fn=[1, 2])
        self.assertEqual(calibration.acceptance(m, 40, "prefilter"), "Cumple")
        m["fn"].append(3)
        self.assertEqual(calibration.acceptance(m, 40, "prefilter"), "Revisar")
        self.assertEqual(calibration.acceptance(m, 41, "prefilter"), "Faltan etiquetas")

    def test_prompt_regression(self):
        for i, value in enumerate((90, 50, 40)):
            evaluation.dump(
                self.root / f"run-{i}.json",
                dict(profile="p" if i < 2 else "q", prompt=str(i), provider="local", model="m", scores={"1": value, "2": 85}),
            )
        (pair,) = calibration.comparisons(self.root, 75)
        self.assertTrue(pair["prompt"])
        self.assertEqual(pair["before"]["n"], 1)
        self.assertIn("recall", pair["drops"])

    async def test_cache_and_budgets(self):
        job = evaluation.load(self.root / "cases.json")[0]
        cfg = self.cfg.model_copy(update=dict(llm_max_input_tokens=100000, llm_daily_usd=1, llm_monthly_usd=2))
        data = dict(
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
            requirements=[dict(name="Go", quote="Go", kind="preferred", status="unknown", evidence_ids=[], explanation="Go")],
        )
        calls = []

        def reply(request):
            calls.append(1)
            return httpx.Response(
                200,
                json={
                    "model": "m",
                    "choices": [{"message": {"content": json.dumps(data)}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            with ai_usage.measure(self.db, 1):
                await score(client, job, self.profile, config=cfg)
                hit = await score(client, job, self.profile, config=cfg)
                self.assertTrue(hit._version["cache_hit"])
                for key in ("llm_daily_usd", "llm_monthly_usd"):
                    with self.assertRaises(ai_usage.BudgetError):
                        await score(client, job, self.profile, config=cfg.model_copy(update={key: 0}), variant="evidence")
                await score(client, job, self.profile, config=cfg, variant="evidence")
            self.assertEqual(len(calls), 2)
            result = ai_usage.summary(self.db, cfg)
            self.assertEqual(result["hits"], 1)
            self.assertAlmostEqual(result["cost_per_opportunity"], 0.0008)
            self.assertEqual(result["budgets"]["daily"]["held"], 0)

    async def test_retry_reserved(self):
        cfg = self.cfg.model_copy(update=dict(llm_max_input_tokens=100000))
        cfg.llm_daily_usd = ai_usage.reserve(cfg)

        def reply(request):
            return httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            with ai_usage.measure(self.db, 1), self.assertRaises(ai_usage.BudgetError):
                await score(client, evaluation.load(self.root / "cases.json")[0], self.profile, config=cfg)
        self.assertEqual(ai_usage.spending(self.db, cfg)["daily"]["held"], cfg.llm_daily_usd)

    def test_metrics(self):
        m = evaluation.metrics({"1": True, "2": False, "3": True, "4": False}, {"1": 90, "2": 75, "3": 60, "4": 40}, 75)
        self.assertEqual((m["tp"], m["tn"], m["fp"], m["fn"]), (1, 1, [2], [3]))
        self.assertEqual((m["precision"], m["recall"], m["precision_at_10"]), (0.5, 0.5, 0.5))
        self.assertAlmostEqual(m["ndcg_at_10"], 0.919720789, places=6)
        self.assertIsNone(evaluation.metrics({}, {}, 75)["precision"])
        self.assertEqual(evaluation.report(self.root, 75, True)["labeled"], 1)
        with self.assertRaises(FileExistsError):
            evaluation.sample(self.db, self.root, 2)

    async def test_comparison(self):
        def reply(request):
            alt = request.url.host == "alt.invalid"
            if alt:
                self.assertNotIn("authorization", request.headers)
            self.assertNotIn(self.profile.personal["email"], request.content.decode())
            data = dict(
                remote_eligible="confirmed",
                geo_evidence="Mexico",
                track="backend_fullstack",
                core_stack_match=10 if alt else 35,
                domain_and_systems_match=20,
                seniority_and_scope_fit=15,
                nice_to_have_and_bonus=12,
                matched_requirements=["Go"],
                missing_critical_requirements=[],
                red_flags=[],
                requirements=[],
            )
            return httpx.Response(
                200,
                json={
                    "model": "served-1",
                    "choices": [{"message": {"content": json.dumps(data)}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50, "prompt_cache_hit_tokens": 10},
                },
            )

        with patch.dict(
            os.environ, ALT_LLM_BASE_URL="https://alt.invalid/v1", ALT_LLM_MODEL="b", ALT_LLM_API_KEY="", LLM_API_KEY="primary-only"
        ):
            other = evaluation.provider(True)
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            for name, cfg, limit in [("a", self.cfg, 2), ("b", other, 1)]:
                await evaluation.replay(self.root, name, cfg, limit, self.db, client, self.profile)
            with self.assertRaises(FileExistsError):
                await evaluation.replay(self.root, "a", self.cfg, 2, self.db, client, self.profile)
        (pair,) = calibration.comparisons(self.root, 75)
        self.assertEqual({p["provider"] for p in pair["providers"]}, {"alt.invalid", "api.deepseek.com"})
        self.assertTrue(all(p["p95"] is not None for p in pair["providers"]))
        runs = evaluation.report(self.root, 75)["runs"]
        self.assertEqual([r["paired"]["n"] for r in runs], [1, 1, 1])
        self.assertEqual([r["paired"]["tp"] for r in runs], [1, 1, 0])
        self.assertEqual(runs[1]["prompt"], runs[2]["prompt"])
        self.assertEqual(runs[1]["resolved_model"], "served-1")
        self.assertEqual(self.db.execute("SELECT sum(match_score) FROM jobs").fetchone()[0], 146)
        rows = ai_usage.report(self.db)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[1]["usd"], 0.00078)
        self.assertEqual(rows[1]["input_tokens"], 200)
        self.assertIsNone(rows[0]["usd"])
        self.assertNotIn("example-secret", str(rows))

    async def test_retry_and_http_error(self):
        replies = [httpx.Response(200, json={"choices": [{"message": {"content": " "}}]}), httpx.Response(429, json={"error": "sensitive"})]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: replies.pop(0))) as client:
            with ai_usage.measure(self.db, 1), self.assertRaises(httpx.HTTPStatusError):
                await ask(client, Score, "test", {}, self.profile, config=self.cfg)
        (row,) = ai_usage.report(self.db)
        self.assertEqual((row["calls"], row["failures"], row["retries"], row["priced"]), (2, 2, 1, 0))
        self.assertNotIn("sensitive", str(row))
        self.assertIsNone(row["usd"])
