import unittest

import httpx

from backend.api import app

ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
# Invalid integer IDs let requests reach FastAPI validation without running a handler.
WRITES = (("POST", "/jobs/invalid/reevaluate"), ("PUT", "/jobs/invalid"))


class MiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver"))

    async def test_cache_control_on_success_redirect_and_errors(self):
        for path, status in (("/activity", 200), ("/activity/", 307), ("/missing", 404)):
            with self.subTest(path=path):
                response = await self.client.get(path)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.headers["cache-control"], "no-store")

    async def test_trusted_hosts(self):
        for host in ("localhost:8000", "127.0.0.1:8000", "testserver"):
            with self.subTest(host=host):
                response = await self.client.get("/activity", headers={"Host": host})
                self.assertEqual(response.status_code, 200)

    async def test_untrusted_hosts_rejected_before_cors(self):
        for host in ("example.org", "localhost.example.org", "sub.localhost", "127.0.0.2"):
            with self.subTest(host=host):
                response = await self.client.get("/activity", headers={"Host": host, "Origin": ORIGINS[0]})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.text, "Invalid host header")
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertNotIn("access-control-allow-origin", response.headers)

    async def test_simple_cors_requests(self):
        for origin in (*ORIGINS, "http://localhost:3001", "https://example.org", None):
            with self.subTest(origin=origin):
                headers = {"Origin": origin} if origin else {}
                response = await self.client.get("/activity", headers=headers)
                self.assertEqual(response.status_code, 200)
                expected = origin if origin in ORIGINS else None
                self.assertEqual(response.headers.get("access-control-allow-origin"), expected)
                self.assertNotIn("access-control-allow-credentials", response.headers)

    async def preflight(self, origin, method, headers):
        return await self.client.options(
            "/jobs/1",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": headers,
            },
        )

    async def test_allowed_preflight(self):
        for origin in ORIGINS:
            for method in ("GET", "POST", "PUT"):
                with self.subTest(origin=origin, method=method):
                    response = await self.preflight(origin, method, "content-type, x-chamba")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["access-control-allow-origin"], origin)
                    methods = response.headers["access-control-allow-methods"].split(",")
                    self.assertEqual({m.strip() for m in methods}, {"GET", "POST", "PUT"})
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    self.assertNotIn("access-control-allow-credentials", response.headers)

    async def test_disallowed_preflight(self):
        for origin, method, headers in (
            ("https://example.org", "PUT", "X-Chamba"),
            (ORIGINS[0], "DELETE", "X-Chamba"),
            (ORIGINS[0], "PUT", "X-Chamba, Authorization"),
        ):
            with self.subTest(origin=origin, method=method, headers=headers):
                response = await self.preflight(origin, method, headers)
                self.assertEqual(response.status_code, 400)
                if origin not in ORIGINS:
                    self.assertNotIn("access-control-allow-origin", response.headers)

    async def test_valid_writes_reach_request_validation(self):
        for method, path in WRITES:
            for origin in (*ORIGINS, None):
                with self.subTest(method=method, origin=origin):
                    headers = {"x-chamba": "1"}
                    if origin:
                        headers["Origin"] = origin
                    response = await self.client.request(method, path, headers=headers)
                    self.assertEqual(response.status_code, 422)
                    self.assertIn(["path", "id"], [e["loc"] for e in response.json()["detail"]])
                    self.assertEqual(response.headers.get("access-control-allow-origin"), origin)
                    self.assertEqual(response.headers["cache-control"], "no-store")

    async def test_write_guard_rejects_before_cors_and_validation(self):
        for method, path in WRITES:
            for headers in (
                {},
                {"Origin": ORIGINS[0]},
                {"Origin": ORIGINS[0], "X-Chamba": "0"},
                {"X-Chamba": "01"},
                {"X-Chamba": "1", "Origin": "null"},
                {"X-Chamba": "1", "Origin": "http://localhost:3001"},
                {"X-Chamba": "1", "Origin": "https://localhost:3000"},
            ):
                with self.subTest(method=method, headers=headers):
                    response = await self.client.request(method, path, headers=headers)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.json(), {"detail": "Origen no permitido"})
                    self.assertNotIn("access-control-allow-origin", response.headers)
                    self.assertNotIn("cache-control", response.headers)

    async def test_write_guard_covers_delete_and_patch(self):
        for method in ("DELETE", "PATCH"):
            with self.subTest(method=method):
                response = await self.client.request(method, "/jobs/1")
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json(), {"detail": "Origen no permitido"})
