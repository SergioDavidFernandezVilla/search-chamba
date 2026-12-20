import base64
import hashlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from backend import api_dependencies, gmail, mailbox, tracking
from backend.api import app
from backend.poll import database


def example(subject="Technical interview", snippet="private excerpt"):
    return dict(
        id="abc",
        threadId="thread",
        internalDate="1767398400000",
        snippet=snippet,
        payload={"headers": [dict(name="Subject", value=subject), dict(name="From", value="Acme <jobs@acme.com>")]},
    )


class MailTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "jobs.db"
        self.enterContext(patch.object(api_dependencies, "database", lambda: database(self.path)))
        self.files = root / "client.json", root / "token.json"
        self.enterContext(patch.object(gmail, "files", return_value=self.files))
        self.api = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers={"X-Chamba": "1"})
        )
        self.db = self.enterContext(closing(api_dependencies.connect()))
        with self.db:
            self.db.execute("INSERT INTO companies VALUES(1,'Acme','lever','acme',1,NULL)")
            self.db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,first_seen_at,status)
                VALUES(1,'a','Backend','url','text','hash','now','submitted')""")
            self.db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(1,'2026-01-01T00:00:00Z')")
        self.apps = tracking.applications(self.db)
        self.db.rollback()

    def test_cursor_per_account(self):
        pages = []

        def reply(request):
            number = int(request.url.params.get("pageToken", "1"))
            pages.append(number)
            return httpx.Response(200, json={"nextPageToken": str(number + 1)} if number < 6 else {})

        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            self.assertTrue(mailbox.scan(self.db, client, [], bearer="mock")["limited"])
            mailbox.scan(self.db, client, [], account="work", bearer="mock")
            self.assertFalse(mailbox.scan(self.db, client, [], bearer="mock")["limited"])
        self.assertEqual(pages, [1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 6])

    def test_double_extension(self):
        self.files[0].with_suffix(".json.json").write_text("{}")
        with self.assertRaisesRegex(gmail.SetupError, "Doble extensión"):
            gmail.credentials()

    async def test_independent_accounts(self):
        from backend import identities

        self.files[0].touch()
        self.files[1].touch()
        named = gmail.account_files("work")[1]
        named.parent.mkdir()
        named.touch()

        def respond(req):
            if req.url.path.endswith("/messages"):
                return httpx.Response(200, json={"messages": [{"id": "abc"}]})
            return httpx.Response(200, json=example())

        factory = httpx.Client
        with (
            patch.object(gmail, "access", side_effect=lambda client, account: account),
            patch.object(gmail, "address", side_effect=lambda client, token: token + "@example.org"),
            patch.object(httpx, "Client", side_effect=lambda **kw: factory(transport=httpx.MockTransport(respond))),
        ):
            self.assertEqual(identities.sync(self.db, self.apps, "")["added"], 2)
            self.assertEqual(identities.sync(self.db, self.apps, "work")["checked"], 0)
            with patch.object(gmail, "address", side_effect=[ValueError(), "work@example.org"]):
                self.assertEqual(identities.sync(self.db, self.apps, "")["failed"], 1)
        rows = (await self.api.get("/mail")).json()["pending"]
        self.assertEqual({r["message_id"] for r in rows}, {"abc", "work:abc"})
        self.assertEqual((await self.api.post("/mail/work:abc/review", json=dict(action="dismiss", revision=0))).status_code, 200)
        self.assertEqual(len((await self.api.get("/mail")).json()["pending"]), 1)
        result = await self.api.put("/mail/identities", json=dict(action="pause", account="work"))
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("refresh_token", result.text)
        self.assertEqual((await self.api.post("/mail/sync?account=work")).status_code, 409)

    async def test_purpose_and_override(self):
        from backend.identities import resolve

        with self.db:
            self.db.execute("UPDATE jobs SET status='scored' WHERE id=1")
        path = "/mail/identities"
        for kind, address in [("alias", "jobs@example.org"), ("forward", "dev@example.org")]:
            self.assertEqual((await self.api.put(path, json=dict(action=kind, email=address))).status_code, 200)

        async def choose(job, key, email):
            return await self.api.put(path + "?job=" + str(job), json=dict(action="choose", purpose=key, email=email))

        self.assertEqual((await choose(0, "cv", "jobs@example.org")).status_code, 200)
        self.assertEqual((await choose(1, "application", "dev@example.org")).status_code, 200)
        self.assertEqual(resolve(self.db, 1, "base")["cv"], "dev@example.org")
        self.assertEqual(resolve(self.db, 2, "base")["cv"], "jobs@example.org")
        self.assertEqual((await choose(1, "form", "jobs@example.org")).status_code, 200)
        self.assertEqual(resolve(self.db, 1, "base")["form"], "jobs@example.org")
        self.assertEqual((await choose(1, "cv", "other@example.org")).status_code, 422)
        self.assertEqual((await self.api.put(path, json=dict(action="remove", email="jobs@example.org"))).status_code, 409)

    def test_recipient_tie(self):
        msg = example()
        msg["payload"]["headers"].append(dict(name="X-Original-To", value="alias@example.org"))
        self.assertEqual(mailbox.match(msg, self.apps + [dict(self.apps[0], id=2, addresses=["alias@example.org"])])[2], 2)

    def test_account_paths(self):
        self.assertEqual(gmail.account_files("primary"), self.files)
        for unsafe in ("../token", "a/b", "", "Work", "primary:work"):
            with self.assertRaises(gmail.SetupError):
                gmail.account_files(unsafe)

    def test_migration_preserves_inbox(self):
        from backend.migrations import migrate

        with self.db:
            self.db.execute("INSERT INTO mail_suggestions VALUES('old','thread',1,'now','receipt',0,NULL)")
            self.db.executescript("DROP TABLE mail_aliases; DROP TABLE mail_accounts; DROP TABLE mail_choices; PRAGMA user_version=4;")
        migrate(self.db)
        migrate(self.db)
        self.assertEqual(self.db.execute("SELECT message_id FROM mail_suggestions").fetchone()[0], "old")
        self.assertEqual(self.db.execute("SELECT account FROM mail_accounts").fetchone()[0], "primary")

    def ingest(self, msg, account="primary", apps=None):
        from backend import inbox

        details = {}
        row = mailbox.match(msg, self.apps if apps is None else apps, details)
        key = ("" if account == "primary" else account + ":") + msg["id"]
        with self.db:
            return inbox.index(self.db, account, key, msg, details, row)

    async def test_external_without_applications(self):
        message = example("Application received")

        def reply(req):
            if req.url.path.endswith("/messages"):
                return httpx.Response(200, json={"messages": [{"id": "abc"}]})
            return httpx.Response(200, json=message)

        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            self.assertEqual(mailbox.scan(self.db, client, [], bearer="mock")["added"], 1)
            self.assertEqual(mailbox.scan(self.db, client, [], bearer="mock")["checked"], 0)
        item = (await self.api.get("/mail")).json()["pending"][0]
        self.assertIsNone(item["job_id"])
        self.assertEqual(item["kind"], "receipt")
        self.assertEqual(item["candidates"], [])
        self.assertEqual((await self.api.post("/mail/abc/review", json=dict(action="dismiss", revision=0))).status_code, 200)
        self.assertEqual((await self.api.get("/mail")).json()["pending"], [])
        self.assertEqual((await self.api.post("/mail/abc/link", json=dict(job_id=1, revision=0))).status_code, 409)

    async def test_duplicate_reference_and_forward(self):
        msg = example()
        msg["payload"]["headers"].append(dict(name="Message-ID", value="<abc@example.org>"))
        self.assertEqual(self.ingest(msg), 1)
        self.assertEqual(self.ingest(msg, "work"), 0)
        other = example("Fwd: Technical interview")
        other["payload"]["headers"].append(dict(name="In-Reply-To", value="<abc@example.org>"))
        other.update(id="xyz", threadId="other")
        self.ingest(other, "dev")
        rows = (await self.api.get("/mail")).json()["pending"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["accounts"], ["dev", "primary", "work"])
        self.assertEqual(sum(len(r["copies"]) for r in rows), 1)
        self.assertEqual(sum(r["forwarded"] for r in rows), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM mail_suggestions").fetchone()[0], 2)

    async def test_manual_binding_and_calendar(self):
        self.ingest(example(), apps=self.apps + [dict(self.apps[0], id=2, title="Frontend")])
        item = (await self.api.get("/mail")).json()["pending"][0]
        self.assertEqual(item["candidates"], [1, 2])
        self.assertIsNone(item["job_id"])
        with self.db:
            self.db.execute("INSERT INTO interviews VALUES('event','2099-01-01T12:00:00Z',1)")
        for revision, status in ((2, 409), (0, 200), (0, 409)):
            result = await self.api.post("/mail/abc/link", json=dict(job_id=1, revision=revision))
            self.assertEqual(result.status_code, status)
        linked = (await self.api.get("/mail")).json()["pending"][0]
        self.assertEqual(linked["job_id"], 1)
        self.assertEqual(len(linked["interviews"]), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM application_events").fetchone()[0], 0)

    async def test_recruiter_confirmation(self):
        msg = example("Recruiter opportunity")
        self.ingest(msg)
        response = await self.api.get("/mail")
        self.assertTrue(response.json()["pending"][0]["recruiter"])
        for value in ("jobs@acme.com", "private excerpt", "Recruiter opportunity"):
            self.assertNotIn(value, response.text)
            self.assertNotIn(value, str(tuple(self.db.execute("SELECT * FROM mail_index").fetchone())))
        self.assertEqual(self.db.execute("SELECT count(*) FROM contacts").fetchone()[0], 0)
        body = dict(alias="Ana", company="Acme")
        result = await self.api.post("/mail/abc/contact", json=body)
        self.assertEqual(result.status_code, 200)
        self.assertEqual((await self.api.post("/mail/abc/contact", json=body)).status_code, 409)
        self.assertEqual((await self.api.get("/mail")).json()["pending"][0]["contact"], result.json()["id"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM contacts").fetchone()[0], 1)

    async def test_link_old_mail(self):
        msg = example()
        msg["internalDate"] = "1700000000000"
        self.ingest(msg, apps=[])
        self.assertEqual((await self.api.post("/mail/abc/link", json=dict(job_id=1, revision=0))).status_code, 409)

    async def test_cross_account_context_is_only_a_suggestion(self):
        msg = example()
        msg["payload"]["headers"].append(dict(name="Message-ID", value="<root@example.org>"))
        self.ingest(msg)
        other = example("Next steps")
        other["payload"]["headers"].append(dict(name="References", value="<root@example.org>"))
        other.update(id="next", threadId="different")
        self.ingest(other, "work", apps=[])
        rows = (await self.api.get("/mail")).json()["pending"]
        followup = next(row for row in rows if row["account"] == "work")
        self.assertIsNone(followup["job_id"])
        self.assertEqual(followup["candidates"], [1])

    def test_loopback_authorization(self):
        self.files[0].write_text(json.dumps(dict(installed=dict(client_id="id", client_secret="private"))))
        # A stale .tmp file from an interrupted run must not block saving a new token.
        self.files[1].with_suffix(".tmp").write_text("stale")
        requests = []
        with ThreadPoolExecutor(max_workers=1) as pool:

            def browser(url):
                query = parse_qs(urlsplit(url).query)
                self.assertEqual(query["scope"], [gmail.SCOPE])
                self.assertEqual(query["code_challenge_method"], ["S256"])
                requests.append(query)

                def send():
                    with httpx.Client(trust_env=False) as client:
                        target = query["redirect_uri"][0]
                        self.assertEqual(urlsplit(target).hostname, "127.0.0.1")
                        self.assertEqual(client.get(target, params={"state": "wrong", "code": "wrong"}).status_code, 400)
                        client.get(target, params={"state": query["state"][0], "code": "demo"}).raise_for_status()

                requests.append(pool.submit(send))
                return True

            def exchange(url, data, timeout):
                self.assertEqual(url, gmail.TOKEN)
                self.assertEqual(data["code"], "demo")
                digest = hashlib.sha256(data["code_verifier"].encode()).digest()
                self.assertEqual(requests[0]["code_challenge"][0], base64.urlsafe_b64encode(digest).decode().rstrip("="))
                return httpx.Response(
                    200, request=httpx.Request("POST", url), json=dict(scope=gmail.SCOPE, refresh_token="demo", access_token="discard")
                )

            with patch.object(gmail.webbrowser, "open", browser), patch.object(gmail.httpx, "post", exchange), patch("builtins.print"):
                gmail.authorize()
            requests[1].result()
        self.assertEqual(json.loads(self.files[1].read_text()), dict(client_id="id", refresh_token="demo"))

    def test_matching(self):
        for text, kind in [
            ("Prueba técnica", "assessment"),
            ("Oferta laboral", "offer"),
            ("Gracias por postularte", "receipt"),
            ("Entrevista final", "final"),
            ("Unfortunately we will not move forward", "rejected"),
            ("Your application", "reply"),
        ]:
            self.assertEqual(mailbox.match(example(text), self.apps)[4], kind)
        self.assertIsNone(mailbox.match(example("newsletter"), self.apps))
        other = dict(self.apps[0], id=2, title="Frontend")
        self.assertIsNone(mailbox.match(example(), self.apps + [other]))
        self.assertEqual(mailbox.match(example("Backend interview"), self.apps + [other])[2], 1)
        self.assertIsNone(mailbox.match(example(), [dict(other, submitted_at="2027-01-01T00:00:00Z")]))
        self.assertIsNone(mailbox.match(example(), [dict(other, events=[dict(stage="rejected")])]))
        self.assertIsNone(mailbox.match(example(), [dict(other, company="Other")]))

    async def test_read_only_review(self):
        self.assertEqual((await self.api.post("/mail/sync")).status_code, 409)
        self.files[0].write_text(json.dumps(dict(installed=dict(client_id="id", client_secret="private"))))
        self.files[1].write_text(json.dumps(dict(client_id="id", refresh_token="secret")))
        calls = []

        def reply(req):
            if str(req.url) == gmail.TOKEN:
                return httpx.Response(200, json=dict(access_token="access", scope=gmail.SCOPE))
            self.assertEqual(req.method, "GET")
            self.assertEqual(req.headers["Authorization"], "Bearer access")
            calls.append(req.url.path)
            if req.url.path.endswith("/messages"):
                return httpx.Response(200, json={"messages": [{"id": "abc"}]})
            return httpx.Response(200, json=example())

        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            self.assertEqual(mailbox.scan(self.db, client, self.apps)["added"], 1)
            self.assertEqual(mailbox.scan(self.db, client, self.apps)["checked"], 0)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.db.execute("SELECT count(*) FROM application_events").fetchone()[0], 0)
        response = await self.api.get("/mail")
        self.assertTrue(response.json()["configured"])
        self.assertNotIn("private", response.text)
        msg = dict(action="accept", stage="technical", revision=0)
        self.assertEqual((await self.api.post("/mail/abc/review", json=msg)).status_code, 200)
        self.assertEqual((await self.api.post("/mail/abc/review", json=msg)).status_code, 409)
        self.assertEqual((await self.api.get("/mail")).json()["pending"], [])
        self.assertEqual(self.db.execute("SELECT stage FROM application_events").fetchone()[0], "technical")
        with self.assertRaises(ValueError):
            gmail.check_scope({"scope": gmail.SCOPE + " gmail.send"})

    async def test_stale_and_receipt(self):
        with self.db:
            for mid, kind in (("a", "receipt"), ("b", "offer")):
                self.db.execute("INSERT INTO mail_suggestions VALUES(?,'thread',1,'now',?,0,NULL)", (mid, kind))
        msg = dict(action="accept", stage="offer", revision=0)
        self.assertEqual((await self.api.post("/mail/a/review", json=msg)).status_code, 422)
        with self.db:
            tracking.record(self.db, 1, tracking.Progress(stage="screen", revision=0))
        self.assertEqual((await self.api.post("/mail/b/review", json=msg)).status_code, 409)
        self.assertEqual((await self.api.post("/mail/b/review", json=dict(action="dismiss", revision=0))).status_code, 200)
        self.assertEqual(self.db.execute("SELECT count(*) FROM application_events").fetchone()[0], 1)

    def test_dpapi_token_roundtrip_and_platform_guard(self):
        import os

        token_path = self.files[1]
        payload = {"client_id": "id", "refresh_token": "super-secret-refresh"}
        with patch.object(gmail.os, "name", "posix"):
            with self.assertRaisesRegex(gmail.SetupError, "Windows nativo"):
                gmail._write_token(token_path, payload, encrypt=True)
            token_path.write_text(json.dumps({"dpapi": "AAAA"}), encoding="utf8")
            with self.assertRaisesRegex(gmail.SetupError, "Linux/Docker"):
                gmail._read_token(token_path)
        if os.name == "nt":
            gmail._write_token(token_path, payload, encrypt=True)
            raw_text = token_path.read_text(encoding="utf8")
            self.assertNotIn("super-secret-refresh", raw_text)
            self.assertIn('"dpapi"', raw_text)
            self.assertEqual(gmail._read_token(token_path), payload)
