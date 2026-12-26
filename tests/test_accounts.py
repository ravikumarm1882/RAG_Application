import os
import unittest
import time
from tempfile import TemporaryDirectory
from threading import Event
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

try:
    import psycopg
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from rag_training.api import create_app
    from rag_training.auth import COOKIE
    from rag_training.google_login import FLOW, GoogleLogin, verified_google
except ImportError as exc:
    if exc.name not in ("fastapi", "httpx", "psycopg", "supabase_auth"):
        raise
    raise unittest.SkipTest("Install the api and test extras.") from exc

ORIGIN = "https://localhost:8000"
DSN = os.getenv("DOCGEMS_TEST_DSN")
ENV = dict(APP_ENV="supabase", DOCGEMS_ORIGIN=ORIGIN, SUPABASE_URL="https://example.supabase.co",
           SUPABASE_PUBLISHABLE_KEY="fixture", DATABASE_URL="unused", DOCGEMS_INVITES="a@example.org")
POST = {"origin": ORIGIN}


def identity(uid, email):
    google = SimpleNamespace(provider="google", user_id=str(uid),
                             identity_data={"email": email, "email_verified": True})
    return SimpleNamespace(email=email, id=str(uid), email_confirmed_at="confirmed",
                           app_metadata={"provider": "google"}, identities=[google],
                           user_metadata={"role": "super_admin"})


def client(config):
    with patch.dict(os.environ, config, clear=True), patch("rag_training.api.load_dotenv"):
        return TestClient(create_app(), base_url=ORIGIN, follow_redirects=False)


class GoogleTests(unittest.TestCase):
    def test_preference_request_isolation(self):
        from concurrent.futures import ThreadPoolExecutor
        from rag_training.preferences import Preferences, resolve
        pipeline = SimpleNamespace(privacy="private", instructions="Workspace")
        def configure(tone):
            return resolve(pipeline, Preferences(tone=tone)).instructions
        with ThreadPoolExecutor(2) as pool:
            simple, technical = pool.map(configure, ["simple", "technical"])
        self.assertIn("simple", simple)
        self.assertNotIn("simple", technical)
        self.assertIn("technical", technical)
        self.assertEqual(pipeline.instructions, "Workspace")
        pipeline.privacy = "cloud"
        self.assertEqual(configure("technical"), "Workspace")

    def test_database_cipher_binding(self):
        import base64
        from rag_training.database_crypto import DatabaseCrypto, DocumentKeyError
        key = base64.b64encode(os.urandom(32)).decode()
        with patch.dict(os.environ, DOCGEMS_DATABASE_KEYS=key, DOCGEMS_DOCUMENT_KEYS=key):
            with self.assertRaises(ValueError):
                DatabaseCrypto()
        with patch.dict(os.environ, {"DOCGEMS_DATABASE_KEYS": key}, clear=True):
            crypto = DatabaseCrypto()
        uid, cid = uuid4(), uuid4()
        fields = dict(question="private", response={"text": "secret"}, revision="edit")
        row = crypto.protect("turns", uid, f"{cid}/1", fields)
        for owner, chat, number in [(uuid4(), cid, 1), (uid, uuid4(), 1), (uid, cid, 2)]:
            with self.assertRaises(DocumentKeyError):
                crypto.turn(owner, chat, dict(row, id=number))
        with self.assertRaises(DocumentKeyError):
            crypto.turn(uid, cid, dict(row, id=1, protected=row["protected"][:-1]))
        self.assertEqual(crypto.turn(uid, cid, dict(row, id=1)), dict(fields, id=1))

    def test_auth_deletion_contract(self):
        import httpx
        uid = uuid4()
        with patch.dict(os.environ, dict(ENV, SUPABASE_SECRET_KEY="sb_secret_fixture"), clear=True):
            google = GoogleLogin()
        with patch("rag_training.google_login.httpx.request", side_effect=[
            httpx.TimeoutException("timeout"), httpx.Response(403), httpx.Response(404, text="gateway"),
            httpx.Response(404, json={"code": "user_not_found"}), httpx.Response(204)
        ]) as send:
            self.assertEqual([google.delete_identity(uid) for _ in range(5)], [False, False, False, True, True])
            send.assert_called_with("DELETE", f"{ENV['SUPABASE_URL']}/auth/v1/admin/users/{uid}",
                                    headers={"apikey": "sb_secret_fixture"}, json={"should_soft_delete": False},
                                    timeout=8, follow_redirects=False)

    def test_retention_configuration(self):
        for value in ("-1", "3651", "7.5", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                client(dict(ENV, DEFAULT_CHAT_RETENTION_DAYS=value))
        with patch.dict(os.environ, dict(ENV, DEFAULT_CHAT_RETENTION_DAYS="0"), clear=True):
            self.assertEqual(GoogleLogin().accounts.retention_default, 0)

    def test_sweep_continues_after_account_failure(self):
        from unittest.mock import MagicMock
        from rag_training.privacy import Privacy
        accounts = MagicMock()
        db = accounts.connection.return_value.__enter__.return_value
        first, second = uuid4(), uuid4()
        db.execute.return_value.fetchall.return_value = [{"id": first}, {"id": second}]
        db.execute.return_value.fetchone.return_value = {"retention_days": 7}
        with patch("rag_training.privacy.expire", side_effect=[HTTPException(503), None]) as expire:
            with self.assertLogs("rag_training.privacy", level="WARNING"):
                Privacy(accounts, {}, None).purge()
            expire.assert_called_with(db, second, 7)

    def test_schedule_runs_immediately_and_retries(self):
        import asyncio
        from rag_training.privacy import Privacy
        service = Privacy(None, {}, None)
        events = []

        async def tick(seconds):
            events.append(seconds)
            if len(events) == 4:
                raise asyncio.CancelledError

        def purge():
            events.append("sweep")
            if len(events) == 1:
                raise HTTPException(503)

        with patch.object(service, "retry_deletions") as retry, patch.object(service, "purge", purge), patch("rag_training.privacy.asyncio.sleep", tick):
            with self.assertLogs("rag_training.privacy", level="WARNING"), self.assertRaises(asyncio.CancelledError):
                asyncio.run(service.schedule())
        self.assertEqual(retry.call_count, 2)
        self.assertEqual(events, ["sweep", 3600, "sweep", 3600])

    def test_pkce_and_callback(self):
        with patch("rag_training.notifications.maintain", return_value=False), patch("rag_training.privacy.Privacy.purge"), \
                patch("rag_training.privacy.Privacy.retry_deletions"), client(ENV) as c:
            self.assertIn('data-mode="supabase"', c.get("/").text)
            result = c.get("/auth/google")
            self.assertIn("code_challenge_method=s256", result.headers["location"].lower())
            self.assertIn("provider=google", result.headers["location"])
            verifier = c.cookies[FLOW]
            with patch.object(GoogleLogin, "exchange", return_value=("opaque", 600)) as exchange:
                response = c.get("/auth/callback?code=sample")
                exchange.assert_called_once_with("sample", verifier, "Browser on unknown device",
                    {"browser": "Browser", "platform": "Unknown", "device": "Unknown"})
                self.assertEqual(response.headers["location"], "/")
                self.assertEqual(c.cookies[COOKIE], "opaque")
                self.assertIn("HttpOnly", response.headers["set-cookie"])
                self.assertNotIn(FLOW, c.cookies)
                # The replay has no PKCE verifier. Verify the audit without opening a real pool.
                with patch("rag_training.accounts.Accounts.failed_login", autospec=True) as audit:
                    self.assertEqual(c.get("/auth/callback?code=sample").headers["location"], "/?signin=failed")
                    audit.assert_called_once_with(unittest.mock.ANY, "failed",
                        {"browser": "Browser", "platform": "Unknown", "device": "Unknown"})
                self.assertEqual(exchange.call_count, 1)
            self.assertEqual(c.post("/auth/me", json={}).status_code, 403)
            c.cookies.clear()
            self.assertEqual(c.get("/v1/documents").status_code, 401)
            self.assertEqual(c.get("/", headers={"host": "other.example"}).status_code, 403)

    def test_identity_and_config(self):
        uid = uuid4()
        user = identity(uid, "x@example.org")
        self.assertEqual(verified_google(user), (uid, user.email))
        user.identities[0].identity_data["email_verified"] = False
        with self.assertRaises(HTTPException):
            verified_google(user)
        with self.assertRaises(ValueError):
            client(dict(ENV, RAG_API_KEY="A" * 32))
        with self.assertRaises(ValueError):
            client(dict(ENV, DOCGEMS_INVITES=""))
        with self.assertRaises(ValueError):
            client(dict(ENV, DOCGEMS_ORIGIN="http://localhost:8000"))


class PersonalLibraryTests(unittest.TestCase):
    def setUp(self):
        from rag_training import RAGPipeline

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ids = {"a": uuid4(), "b": uuid4()}
        self.started, self.release = Event(), Event()

        def profile(session, *, include_preferences=False):
            from rag_training.preferences import Preferences
            if session not in self.ids:
                raise HTTPException(401, "Sign in first.")
            return {"id": self.ids[session], "preferences": Preferences()}

        def embed(text):
            if "paused" in text:
                self.started.set()
                self.release.wait(10)
            return [1., 0.]

        def pipeline(path, **options):
            return RAGPipeline(path, embedder=embed, embedding_model="test", **options)

        self.client = client(ENV)
        self.addCleanup(self.client.close)
        for name, options in [
            ("rag_training.usage.Usage.counters", dict(return_value=({"daily": 0, "monthly": 0, "tokens": 0}, None))),
            ("rag_training.api.ACCOUNT_ROOT", dict(new=self.root)),
            ("rag_training.accounts.Accounts.profile", dict(side_effect=profile)),
            ("rag_training.notifications.document", dict(return_value=None)),
            ("rag_training.api.RAGPipeline", dict(side_effect=pipeline)),
        ]:
            mocked = patch(name, **options)
            mocked.start()
            self.addCleanup(mocked.stop)
        self.addCleanup(self.release.set)
        self.client.headers.update(POST)

    def switch(self, user):
        self.client.cookies.set(COOKIE, user)

    def listing(self):
        response = self.client.get("/v1/documents")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def upload(self, data, name="same.txt"):
        return self.client.post("/v1/documents/upload", params={"revision": self.listing()["revision"]},
                                headers={"X-Document-Upload": "1"}, files={"files": (name, data)})

    def delete(self, name):
        return self.client.post("/v1/documents", json={
            "action": "delete", "name": name, "revision": self.listing()["revision"]})

    def finish(self, response):
        self.assertEqual(response.status_code, 202)
        for _ in range(250):
            job = self.client.get("/v1/documents/job").json()
            self.assertEqual(job["id"], response.json()["id"])
            if job["state"] != "running":
                self.assertEqual(job["state"], "complete", job)
                return
            time.sleep(.02)
        self.fail("Indexing did not finish")

    def search(self, word="policy", mode="bm25"):
        result = self.client.post("/v1/retrieve", json={"question": word, "mode": mode})
        self.assertEqual(result.status_code, 200)
        return [item["text"] for item in result.json()]

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    def test_encrypted_workspace_transfer(self):
        self.test_workspace_scope_search_import_and_settings()
        files = list(self.root.rglob("same.txt"))
        self.assertTrue(files)
        for path in files:
            self.assertNotIn(b"Policy", path.read_bytes())

    def test_workspace_scope_search_import_and_settings(self):
        self.switch("a")
        url = "/v1/workspaces"
        header = "X-DocGems-Workspace"
        self.finish(self.upload("Policy default"))
        config = dict(name="Research", instructions="Use bullets", chunk_size=300, top_k=2)
        key = self.client.post(url, json=config).json()["id"]
        self.assertEqual(self.client.post(url, json=config).status_code, 409)
        self.client.headers[header] = key
        self.assertEqual(self.listing()["documents"], [])
        self.finish(self.upload("Policy research"))
        self.assertEqual(self.search(), ["Policy research"])
        self.assertEqual(self.client.get("/v1/usage").json()["used"]["documents"], 2)
        found = self.client.post(url + "/search", json={"question": "policy"}).json()
        self.assertEqual({item["name"] for item in found}, {"Default", "Research"})
        self.assertEqual(self.client.post(url + "/settings", json={**config, "chunk_size": 600}).json(),
                         {"reindex": True})
        self.assertEqual(self.client.post("/v1/documents/labels", json={
            "name": "same.txt", "folder": "Policies"}).status_code, 200)
        archive = self.client.get(url + "/export")
        self.assertEqual(archive.status_code, 200)
        response = self.client.post(url + "/import", headers={"X-Document-Upload": "1"},
                                    files={"workspace": ("bundle.zip", archive.content)})
        self.assertEqual(response.status_code, 201, response.text)
        self.client.headers[header] = response.json()["id"]
        self.assertEqual(self.search(), ["Policy research"])
        self.assertEqual(self.listing()["documents"][0]["labels"]["folder"], "Policies")
        copy = next(row for row in self.client.get(url).json() if row["id"] == response.json()["id"])
        self.assertEqual((copy["chunk_size"], copy["instructions"]), (600, "Use bullets"))
        self.assertNotEqual(copy["name"], "Research")
        self.switch("b")
        self.assertEqual(self.client.get("/v1/documents").status_code, 404)
        self.client.headers[header] = "../other"
        self.assertEqual(self.client.get(url).status_code, 422)
        del self.client.headers[header]
        self.assertEqual(self.client.post(url + "/search", json={"question": "policy"}).json(), [])
        self.switch("a")
        self.assertEqual(self.search(), ["Policy default"])

    def test_workspace_index_settings_and_prompt_scope(self):
        import json
        from rag_training.pipeline import RAGPipeline

        self.switch("a")
        config = dict(name="Notes", instructions="Use bullet points", chunk_size=300, top_k=1)
        key = self.client.post("/v1/workspaces", json=config).json()["id"]
        header = "X-DocGems-Workspace"
        self.client.headers[header] = key
        self.finish(self.upload("policy " * 120))
        self.assertEqual(self.listing()["chunks"], 3)
        self.assertEqual(len(self.search()), 1)
        change = self.client.post("/v1/workspaces/settings", json={**config, "chunk_size": 600, "top_k": 3})
        self.assertTrue(change.json()["reindex"])
        self.finish(self.client.post("/v1/documents", json={"action": "index", "revision": self.listing()["revision"]}))
        self.assertEqual(self.listing()["chunks"], 2)
        self.assertEqual(len(self.search()), 2)
        prompts = []

        def generate(prompt, docs):
            prompts.append(prompt)
            return {"claims": []}

        original = RAGPipeline.answer_passages

        def record(rag, question, passages):
            with patch.object(rag, "generator", generate):
                return original(rag, question, passages)

        with patch.object(RAGPipeline, "answer_passages", record):
            for space in [key, "default"]:
                self.client.headers[header] = space
                if space == "default":
                    self.finish(self.upload("policy " * 120))
                    self.assertEqual(self.listing()["chunks"], 1)
                response = self.client.post("/v1/ask", json={"question": "policy", "mode": "bm25"})
                self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(prompts[0])["workspace_preferences"], "Use bullet points")
        self.assertEqual(prompts[1], "policy")

    def test_failed_import_is_invisible(self):
        import io
        import json
        from zipfile import ZipFile

        self.switch("a")
        for name, body, expected in [("../bad.txt", b"bad", 422), ("bad.txt", b"   ", 503)]:
            bundle = io.BytesIO()
            with ZipFile(bundle, "w") as archive:
                archive.writestr("workspace.json", json.dumps(dict(version=1, settings=dict(name="Test"),
                                                                   files=[dict(name=name)])))
                archive.writestr("files/1", body)
            result = self.client.post("/v1/workspaces/import", headers={"X-Document-Upload": "1"},
                                      files={"workspace": ("test.zip", bundle.getvalue())})
            self.assertEqual(result.status_code, expected, result.text)
            self.assertEqual(len(self.client.get("/v1/workspaces").json()), 1)

    def test_concurrent_jobs_and_private_content(self):
        self.switch("a")
        first = self.upload("Policy paused")
        self.assertTrue(self.started.wait(5))
        self.assertEqual(self.client.get("/v1/documents").status_code, 409)
        self.switch("b")
        self.assertEqual(self.client.get("/v1/documents/job").json(), {})
        self.assertEqual(self.listing()["documents"], [])
        self.finish(self.upload("Policy Clover"))
        self.assertEqual(self.search(), ["Policy Clover"])
        self.switch("a")
        self.release.set()
        self.finish(first)
        self.assertEqual(self.search(), ["Policy paused"])
        self.assertEqual(self.search("Clover"), [])
        answer = self.client.post("/v1/ask", json={"question": "Clover", "mode": "bm25"})
        self.assertEqual(answer.json(), {"status": "insufficient_evidence", "claims": [],
                                         "review": {"reason": "no_passages"}})
        self.finish(self.upload("Policy Orchid"))
        self.assertEqual(self.search(), ["Policy Orchid"])
        self.assertEqual(self.search(mode="dense"), ["Policy Orchid"])
        self.finish(self.upload("Secret", "only-a.txt"))
        self.switch("b")
        self.assertEqual(self.delete("only-a.txt").status_code, 404)
        self.assertEqual(self.client.get("/v1/documents/preview?name=only-a.txt").status_code, 404)
        self.assertEqual(self.client.post("/v1/documents/labels", json={"name": "only-a.txt"}).status_code, 404)
        self.assertEqual(self.client.get("/v1/documents?search=Secret").json()["documents"], [])
        self.assertEqual(self.search(mode="dense"), ["Policy Clover"])
        self.finish(self.delete("same.txt"))
        self.assertEqual(self.listing()["documents"], [])
        self.assertEqual(self.client.get("/ready").status_code, 503)
        self.assertFalse((self.root / str(self.ids["b"]) / "active.json").exists())
        self.switch("a")
        self.assertEqual(self.search(), ["Policy Orchid"])
        self.assertEqual(self.search("Secret"), ["Secret"])

    def test_storage_and_file_limits(self):
        self.client.close()
        self.client = client(dict(ENV, FREE_STORAGE_MB="1", FREE_MAX_DOCUMENTS="1",
                                  PREMIUM_USER_IDS=str(self.ids["b"])))
        self.client.headers.update(POST)
        self.addCleanup(self.client.close)
        self.assertEqual(self.client.get("/v1/usage").status_code, 401)
        self.switch("a")
        self.finish(self.upload("small"))
        self.assertEqual(self.upload("another", "new.txt").status_code, 413)
        self.assertEqual(self.upload("x" * (1024**2 + 1)).status_code, 413)
        self.finish(self.upload("updated"))
        data = self.client.get("/v1/usage").json()
        self.assertEqual(data["used"]["storage"], 12)
        self.assertEqual(data["used"]["archived"], 5)
        self.assertEqual(data["warnings"], ["documents"])
        key = self.client.post("/v1/workspaces", json={"name": "Other"}).json()["id"]
        self.client.headers["X-DocGems-Workspace"] = key
        self.assertEqual(self.upload("extra").status_code, 413)
        del self.client.headers["X-DocGems-Workspace"]
        self.switch("b")
        data = self.client.get("/v1/usage").json()
        self.assertEqual(data["limits"]["plan"], "premium")
        self.assertEqual(data["used"]["documents"], 0)
        self.switch("a")
        self.finish(self.delete("same.txt"))
        self.assertEqual(self.client.get("/v1/usage").json()["used"]["storage"], 0)

    def test_session_and_path_boundaries(self):
        self.assertEqual(self.client.get("/v1/documents/job").status_code, 401)
        self.assertEqual(self.client.post("/v1/documents", json={
            "action": "index", "revision": ""}).status_code, 401)
        self.assertEqual(self.client.post("/v1/documents/upload?revision=x",
                         headers={"X-Document-Upload": "1"}, files={"files": ("a.txt", "a")}).status_code, 401)
        self.switch("a")
        self.assertEqual(self.upload("data", "../other.txt").status_code, 422)
        self.client.headers.update({"X-DocGems-Account": str(self.ids["b"])})
        for path in ("/v1/documents", "/v1/documents/job", "/ready"):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post("/v1/documents", json={
            "action": "index", "revision": ""}).status_code, 401)


@unittest.skipUnless(DSN, "Use a disposable PostgreSQL database for account integration tests.")
class DatabaseTests(unittest.TestCase):
    def post_pending_deletion(self, user, **kwargs):
        with self.assertLogs("rag_training.privacy", level="WARNING") as logs:
            response = user.post("/v1/privacy/delete", **kwargs)
        self.assertEqual(logs.output, [
            "WARNING:rag_training.privacy:Account cleanup pending. Retrying next hour."
        ])
        return response

    def setUp(self):
        self.owner, self.member, self.other = uuid4(), uuid4(), uuid4()
        self.db = psycopg.connect(DSN, autocommit=True)
        self.addCleanup(self.db.close)
        self.db.execute(Path("migrations/001_accounts.sql").read_text())
        self.db.execute(Path("migrations/002_conversations.sql").read_text())
        self.db.execute(Path("migrations/003_usage.sql").read_text())
        self.db.execute(Path("migrations/004_admin.sql").read_text())
        self.db.execute(Path("migrations/005_privacy.sql").read_text())
        self.db.execute(Path("migrations/006_chat.sql").read_text())
        self.db.execute(Path("migrations/007_workspaces.sql").read_text())
        self.db.execute(Path("migrations/008_account_deletion.sql").read_text())
        self.db.execute(Path("migrations/009_database_encryption.sql").read_text())
        self.db.execute(Path("migrations/010_privacy_administration.sql").read_text())
        self.db.execute(Path("migrations/011_user_preferences.sql").read_text())
        self.db.execute(Path("migrations/012_session_audit.sql").read_text())
        with self.db.transaction():
            self.db.execute(Path("migrations/013_workspace_performance.sql").read_text())
        self.db.execute(Path("migrations/014_organizations.sql").read_text())
        self.db.execute(Path("migrations/015_commercial.sql").read_text())
        self.db.execute(Path("migrations/016_document_jobs.sql").read_text())
        self.db.execute(Path("migrations/017_notifications.sql").read_text())
        self.config = dict(ENV, DOCGEMS_BOOTSTRAP_ID=str(self.owner),
                           DOCGEMS_INVITES=",".join(f"{u}@example.org" for u in
                                                   (self.owner, self.member, self.other)),
                           DATABASE_URL=psycopg.conninfo.make_conninfo(DSN, options="-c role=docgems_backend"))

    def login(self, uid):
        c = client(self.config)
        self.addCleanup(c.close)
        response = SimpleNamespace(session=SimpleNamespace(expires_in=3600),
                                   user=identity(uid, f"{uid}@example.org"))
        with patch("supabase_auth.SyncGoTrueClient.exchange_code_for_session", return_value=response):
            c.get("/auth/google")
            result = c.get("/auth/callback?code=fixture")
            self.assertEqual(result.headers["location"], "/")
        return c

    def test_notification_center(self):
        path = "/v1/notifications"
        a, b = self.login(self.owner), self.login(self.member)
        a.headers.update({**POST, "X-DocGems-Account": str(self.owner)})
        b.headers.update({**POST, "X-DocGems-Account": str(self.member)})
        first = a.get(path)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["unread"], 2)
        item = first.json()["items"][0]["id"]
        self.assertEqual(b.post(path+"/read?item="+item, json={}).status_code, 404)
        self.assertEqual(a.post(path+"/read?item="+item, json={}).status_code, 200)
        self.assertEqual(a.get(path).json()["unread"], 1)
        self.assertEqual(a.post(path+"/read", json={}).status_code, 200)
        self.assertEqual(a.get(path).json()["unread"], 0)
        self.assertEqual(b.get(path).json()["unread"], 2)
        options = dict(first.json()["preferences"], email_security=False, email_invitations=False)
        self.assertEqual(b.post(path+"/preferences", json=options).status_code, 200)
        self.assertNotEqual(a.get(path).json()["preferences"], b.get(path).json()["preferences"])
        org = a.post("/v1/organizations", json={"name":"Lab"}).json()["id"]
        with patch("rag_training.teams.deliver") as smtp:
            result = a.post("/v1/organizations/"+org+"/invite", json={"email":str(self.member)+"@example.org"})
            self.assertIn("code", result.json())
            smtp.assert_not_called()
        self.assertEqual(b.get(path).json()["items"][0]["kind"], "invitation")
        again = self.login(self.member)
        again.headers.update({"X-DocGems-Account":str(self.member)})
        kinds = [row["kind"] for row in again.get(path).json()["items"]]
        self.assertEqual(kinds.count("welcome"), 1)
        self.assertEqual(kinds.count("signin"), 2)

    def test_business_email(self):
        from rag_training import notifications
        from rag_training.google_login import GoogleLogin
        self.config.update(DOCGEMS_EMAIL_PROVIDER="resend", RESEND_API_KEY="fixture",
                           DOCGEMS_EMAIL_FROM="test@example.org")
        with patch.dict(os.environ, self.config, clear=True), patch("rag_training.notifications.httpx.post") as post:
            db = GoogleLogin().accounts
            self.addCleanup(self.db.execute, "DELETE FROM docgems.notifications WHERE user_id=%s", (self.owner,))
            a = self.login(self.owner)
            a.headers.update({**POST, "X-DocGems-Account": str(self.owner)})
            post.return_value = SimpleNamespace(is_success=False, status_code=429)
            self.assertTrue(notifications.dispatch(db))
            key = post.call_args.kwargs["headers"]["Idempotency-Key"]
            post.return_value = SimpleNamespace(is_success=True)
            self.assertTrue(notifications.dispatch(db))
            self.assertFalse(notifications.dispatch(db))
            self.db.execute("UPDATE docgems.notifications SET due=now() WHERE user_id=%s", (self.owner,))
            self.assertTrue(notifications.dispatch(db))
            self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], key)
            self.assertEqual(post.call_args.kwargs["json"]["to"], [str(self.owner)+"@example.org"])
            post.reset_mock()
            notifications.document(db, self.owner, False)
            self.assertFalse(notifications.dispatch(db))
            options = dict(a.get("/v1/notifications").json()["preferences"], email_documents=True)
            a.post("/v1/notifications/preferences", json=options)
            notifications.document(db, self.owner, True)
            self.assertTrue(notifications.dispatch(db))
            self.assertIn("complete", post.call_args.kwargs["json"]["subject"])
            notifications.invitation(self.db, db, str(self.member)+"@example.org", "sample-code")
            self.assertIn("sample-code", post.call_args.kwargs["json"]["text"])

    def test_cloud_schema(self):
        from rag_training.cloud_check import schema
        self.assertFalse(schema(self.db))
        with self.db.transaction():
            self.db.execute("SET LOCAL ROLE docgems_backend")
            self.assertTrue(schema(self.db))

    def test_two_organizations(self):
        from rag_training.pipeline import RAGPipeline
        def build(path, **opts):
            return RAGPipeline(path,embedder=lambda _: [1.,0.],embedding_model="test",**opts)
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT",Path(tmp)):
            self.config["FREE_DAILY_QUESTIONS"]="2"
            a,b=[self.login(i) for i in (self.member,self.other)]
            base="/v1/organizations"
            header="X-DocGems-Workspace"
            keys=[]
            for c,uid,word in [(a,self.member,"violet"),(b,self.other,"orange")]:
                c.headers.update({**POST,"X-DocGems-Account":str(uid)})
                key="org-"+c.post(base,json={"name":word}).json()["id"]
                keys.append(key)
                folder=Path(tmp)/key/"documents"
                folder.mkdir(parents=True)
                (folder/"policy.txt").write_text("The policy identifier is "+word+".")
            with self.subTest("shared usage"):
                pipelines={}
                def factory(path,**kwargs):
                    if path not in pipelines:
                        pipelines[path]=build(path,**kwargs)
                        pipelines[path].index(path/"documents")
                    return pipelines[path]
                with patch("rag_training.api.RAGPipeline",side_effect=factory):
                    def get(c,key,status,word=None):
                        c.headers[header]=key
                        r=c.post("/v1/retrieve",json={"question":"policy identifier"})
                        self.assertEqual(r.status_code,status,r.text[:180])
                        if word:
                            self.assertIn(word,r.text)
                            self.assertNotIn("orange" if word=="violet" else "violet",r.text)
                    get(b,keys[0],404)
                    get(a,keys[0],200,"violet")
                    code=a.post(base+"/"+keys[0][4:]+"/invite",json={"email":str(self.other)+"@example.org"}).json()["code"]
                    self.assertEqual(b.post(base+"/accept",json={"code":code}).status_code,200)
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        first=pool.submit(get,a,keys[0],200,"violet")
                        second=pool.submit(get,b,keys[1],200,"orange")
                        first.result()
                        second.result()
                    get(a,keys[0],429)
                    self.assertEqual(b.get("/v1/usage").json()["used"]["daily"],1)
                    get(b,keys[0],429)
                    get(b,keys[1],200,"orange")
                    # Reopen independent snapshots with empty in-memory caches.
                    from shutil import copytree
                    with TemporaryDirectory() as restored:
                        for key,word,other in [(keys[0],"violet","orange"),(keys[1],"orange","violet")]:
                            path=copytree(Path(tmp)/key,Path(restored)/key)
                            rag=build(path,strategy="auto")
                            for attempt in range(2):
                                hits=rag.retrieve("policy identifier")
                                self.assertIn(word,str(hits))
                                self.assertNotIn(other,str(hits))

    def test_organization_controls(self):
        from scripts.purge_organization import purge

        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT",Path(tmp)), patch(
                "rag_training.api.RAGPipeline.retrieve",return_value=[]):
            a,b,admin = self.login(self.member),self.login(self.other),self.login(self.owner)
            for c,i in ((a,self.member),(b,self.other),(admin,self.owner)):
                c.headers.update({**POST,"X-DocGems-Account":str(i)})
            base="/v1/organizations"
            org=a.post(base,json={"name":"Research"}).json()["id"]
            url=base+"/"+org
            self.assertEqual(a.post(base,json={"name":"Second"}).status_code,409)
            self.assertEqual(a.post(url+"/profile",json={"name":"Policy","branding":"Team"}).status_code,200)
            self.assertEqual(a.post(url+"/budget",json={"members":1}).status_code,403)
            self.assertEqual(admin.post(url+"/budget",json={"members":1}).status_code,200)
            recipient=str(self.other)+"@example.org"
            with patch("rag_training.teams.deliver",return_value=True) as send:
                invitation=a.post(url+"/invite",json={"email":recipient}).json()
                self.assertTrue(invitation["sent"])
                self.assertNotIn("code",invitation)
                code=send.call_args.args[1]
            self.assertEqual(b.post(base+"/accept",json={"code":code}).status_code,409)
            self.assertEqual(admin.post(url+"/budget",json={"members":2}).status_code,200)
            self.assertEqual(b.post(base+"/accept",json={"code":code}).status_code,200)
            self.assertEqual(a.post(url+"/members/"+str(self.other)+"/cap",json={"daily":1}).status_code,200)
            b.headers["X-DocGems-Workspace"]="org-"+org
            for expected in [200,429]:
                r=b.post("/v1/retrieve",json={"question":"policy"})
                self.assertEqual(r.status_code,expected,r.text)
            sid=a.post(url+"/spaces",json={"name":"Personal","kind":"private"}).json()["id"]
            b.headers["X-DocGems-Workspace"]="org-"+org+"."+sid
            self.assertEqual(b.get("/v1/documents").status_code,404)
            self.assertEqual(b.get(base).json()[0]["spaces"],[])
            self.assertIn("member.cap",[e["action"] for e in a.get(url+"/members").json()["events"]])
            self.assertEqual(a.post(url+"/status",json={"action":"delete","confirm":"Policy"}).status_code,200)
            with self.assertRaises(ValueError):
                purge(self.db,Path(tmp),org)
            self.db.execute("UPDATE docgems.organizations SET delete_after=now()-interval '1 day' WHERE id=%s",(org,))
            purge(self.db,Path(tmp),org,True)
            self.assertEqual(a.get(base).json(),[])

    def test_team_access_and_lifecycle(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT",Path(tmp)):
            a,b = self.login(self.member),self.login(self.other)
            for c,i in ((a,self.member),(b,self.other)):
                c.headers.update({**POST,"X-DocGems-Account":str(i)})
            base="/v1/organizations"
            org=a.post(base,json={"name":"Research"}).json()["id"]
            url=base+"/"+org
            invitation={"email":str(self.other)+"@example.org","role":"editor"}
            def invite():
                return a.post(url+"/invite",json=invitation).json()["code"]
            old=invite()
            code=invite()
            self.assertEqual(b.post(base+"/accept",json={"code":old}).status_code,404)
            self.assertTrue(b.post(base+"/accept",json={"code":code,"decline":True}).json()["declined"])
            self.assertEqual(b.post(base+"/accept",json={"code":invite()}).status_code,200)
            sid=a.post(url+"/spaces",json={"name":"Finance","kind":"team"}).json()["id"]
            key="org-"+org+"."+sid
            folder=Path(tmp)/("org-"+org)/"workspaces"/sid/"documents"
            folder.mkdir(parents=True)
            (folder/"record.txt").write_bytes(b"notes")
            b.headers["X-DocGems-Workspace"]=key
            self.assertEqual(b.get("/v1/documents").status_code,404)
            grant=url+"/spaces/"+sid+"/"+str(self.other)
            self.assertEqual(a.post(grant,json={"role":"viewer"}).status_code,200)
            self.assertIn("record.txt",b.get("/v1/documents?page_size=1").text)
            self.assertEqual(b.get("/v1/usage").json()["used"]["documents"],1)
            self.assertEqual(b.post("/v1/documents",json={"action":"index"}).status_code,403)
            self.assertEqual(b.get("/v1/documents/download?name=record.txt").content,b"notes")
            self.assertEqual(a.post(url+"/status",json={"action":"suspend"}).status_code,200)
            self.assertEqual(b.get("/v1/documents").status_code,403)
            self.assertEqual(a.post(url+"/status",json={"action":"activate"}).status_code,200)
            self.assertEqual(a.post(grant,json={"role":"remove"}).status_code,200)
            self.assertEqual(b.get("/v1/documents").status_code,404)
            self.assertEqual(b.post(url+"/status",json={"action":"leave"}).status_code,200)
            self.assertEqual(b.get(base).json(),[])
            self.assertEqual(a.post(url+"/status",json={"action":"delete","confirm":"Research"}).status_code,200)
            self.assertTrue(a.get(base).json()[0]["delete_after"])
            self.assertEqual(a.post(url+"/status",json={"action":"cancel"}).status_code,200)

    def test_organization_access(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch(
                "rag_training.api.RAGPipeline.retrieve", return_value=[]):
            a,b,c = [self.login(i) for i in (self.member,self.other,self.owner)]
            for client_,uid in zip((a,b,c),(self.member,self.other,self.owner)):
                client_.headers.update({**POST,"X-DocGems-Account":str(uid)})
            base = "/v1/organizations"
            r = a.post(base,json={"name":"Research"})
            self.assertEqual(r.status_code,201,r.text)
            org = r.json()["id"]
            url = base+"/"+org
            invite = a.post(url+"/invite",json={"email":f"{self.other}@example.org"})
            self.assertEqual(invite.status_code,200,invite.text)
            data = {"code":invite.json()["code"]}
            for client_,status in ((c,404),(b,200),(b,404)):
                r = client_.post(base+"/accept",json=data)
                self.assertEqual(r.status_code,status,r.text)
            self.assertEqual(b.get(base).json()[0]["role"], "viewer")
            self.assertEqual(c.get(base).json(), [])
            self.assertEqual(len(a.get(url+"/members").json()["members"]),2)
            self.assertEqual(b.get(url+"/members").status_code,403)
            key = "org-"+org
            folder = Path(tmp)/key/"documents"
            folder.mkdir(parents=True,exist_ok=True)
            (folder/"shared.txt").write_text("Research")
            self.assertNotIn("shared.txt",b.get("/v1/documents").text)
            for client_ in (a,b,c):
                client_.headers["X-DocGems-Workspace"] = key
            self.assertEqual(c.get("/v1/documents").status_code,404)
            r = b.get("/v1/documents")
            self.assertIn("shared.txt",r.text)
            self.assertEqual(b.post("/v1/documents",json={"action":"index"}).status_code,403)
            r = b.post("/v1/chats/send",json={"question":"Research?","action":"retrieve"})
            self.assertEqual(r.status_code,200,r.text)
            self.assertNotIn("Research?",a.get("/v1/chats").text)
            self.assertEqual(a.get("/v1/usage").status_code,200)
            member = url+"/members/"+str(self.other)
            for role in ("editor","admin","remove"):
                r = a.post(member,json={"role":role})
                self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(b.get("/v1/documents").status_code,404)
            self.assertEqual(b.get("/v1/chats").status_code,404)

    def test_workspace_defaults_are_sparse_private_and_versioned(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch(
                "rag_training.api.RAGPipeline.ask", autospec=True, return_value=[]) as ask:
            user = self.login(self.member)
            user.headers.update({**POST, "X-DocGems-Account": str(self.member)})
            base = "/v1/preferences"
            path = base + "/workspace"
            key = user.post("/v1/workspaces", json={"name": "Review"}).json()["id"]
            headers = {"X-DocGems-Workspace": key}
            profile = {"tone": "simple", "format": "table", "temporary": True}
            self.assertEqual(user.post(base, json={"version": 0, "preferences": profile}).status_code, 200)
            choices = {"tone": "auto", "answer_mode": "deep", "search": "dense"}
            change = {"version": 1, "overrides": choices}
            self.assertEqual(user.post(path, json=change).status_code, 422)
            other = self.login(self.other)
            other.headers.update({**POST, "X-DocGems-Account": str(self.other)})
            self.assertEqual(other.get(base, headers=headers).status_code, 404)
            for bad in ({"temporary": False}, {"instructions": "x"}, {"tone": None}, {"search": "web"}):
                self.assertEqual(user.post(path, headers=headers, json={
                    "version": 1, "overrides": bad}).status_code, 422)
            result = user.post(path, headers=headers, json=change)
            self.assertEqual(result.json()["overrides"], choices)
            self.assertEqual(user.post(path, headers=headers, json=change).status_code, 409)
            self.assertEqual(user.get(base).json()["overrides"], {})
            profile["format"] = "steps"
            user.post(base, json={"version": 2, "preferences": profile})
            self.assertEqual(user.get(base, headers=headers).json()["overrides"], choices)
            query = {"action": "ask", "question": "test"}
            result = user.post("/v1/chats/send", headers=headers, json=query).json()
            self.assertTrue(result["temporary"])
            replay = result["response"]["replay"]
            self.assertEqual(replay["presentation"]["format"], "steps")
            self.assertEqual(replay["presentation"]["tone"], "auto")
            self.assertEqual(replay["answer_mode"], "deep")
            self.assertEqual(ask.call_args.kwargs["mode"], "dense")
            user.post("/v1/ask", headers=headers, json={
                "question": "test", "answer_mode": "quick", "mode": "bm25", "presentation": {"tone": "friendly"}})
            self.assertEqual(ask.call_args.kwargs["mode"], "bm25")
            self.assertEqual(ask.call_args.args[0].answer_mode, "quick")
            self.assertIn("friendly", ask.call_args.args[0].instructions)
            user.post(base + "/reset", json={"version": 3})
            self.assertEqual(user.get(base, headers=headers).json()["overrides"], choices)
            cleared = user.post(path, headers=headers, json={"version": 4, "overrides": {}})
            self.assertEqual(cleared.json()["overrides"], {})
            user.post("/v1/ask", headers=headers, json={"question": "test"})
            self.assertEqual(ask.call_args.args[0].answer_mode, "balanced")

    def test_appearance_update_is_scoped_and_versioned(self):
        user, other = self.login(self.member), self.login(self.other)
        headers = {**POST, "X-DocGems-Account": str(self.member)}
        base = "/v1/preferences"
        path = base + "/appearance"
        saved = user.post(base, headers=headers, json={
            "version": 0, "preferences": {"temporary": True, "reading": "light", "tone": "simple"}})
        self.assertEqual(saved.status_code, 200)
        change = {"version": 1, "appearance": {"theme": "dark", "shortcuts": False}}
        self.assertEqual(other.post(path, headers=headers, json=change).status_code, 401)
        for bad in ({"theme": "blue"}, {"temporary": False}, {"shortcuts": "true"}):
            self.assertEqual(user.post(path, headers=headers, json={
                "version": 1, "appearance": bad}).status_code, 422)
        result = user.post(path, headers=headers, json=change).json()
        self.assertEqual(set(result), {"appearance", "version"})
        self.assertEqual(result["version"], 2)
        self.assertEqual(result["appearance"]["theme"], "dark")
        self.assertFalse(result["appearance"]["shortcuts"])
        self.assertEqual(user.post(path, headers=headers, json=change).status_code, 409)
        expected = saved.json()["preferences"]
        expected["appearance"] = result["appearance"]
        self.assertEqual(user.get(base, headers=headers).json()["preferences"], expected)

    def test_personal_preferences(self):
        user, other = self.login(self.member), self.login(self.other)
        user.headers.update({**POST, "X-DocGems-Account": str(self.member)})
        base = "/v1/preferences"
        self.assertEqual(other.get(base, headers=user.headers).status_code, 401)
        self.assertEqual(user.get(base).json()["version"], 0)
        for bad in ({"instructions": "private"}, {"provider": "cloud"}, {"search": "cloud"}):
            self.assertEqual(user.post(base, json={"version": 0, "preferences": bad}).status_code, 422)
        change = {"version": 0, "preferences": {"temporary": True, "tone": "simple", "search": "dense",
                                                "answer_mode": "deep"}}
        saved = user.post(base, json=change)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(user.post(base, json=change).status_code, 409)
        self.assertEqual(user.get(base).json(), saved.json())
        other.headers.update({"X-DocGems-Account": str(self.other)})
        self.assertEqual(other.get(base).json()["version"], 0)
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch(
                "rag_training.api.RAGPipeline.ask", autospec=True, return_value=[]) as ask:
            response = user.post("/v1/chats/send", json={"action": "ask", "question": "test"})
            self.assertTrue(response.json()["temporary"])
            self.assertIn("simple", ask.call_args.args[0].instructions)
            self.assertEqual(ask.call_args.args[0].answer_mode, "deep")
            self.assertEqual(ask.call_args.kwargs["mode"], "dense")
            retry = user.post("/v1/chats/send", json={"action": "ask", "question": "test",
                "files": ["scope.txt"], "presentation": {"format": "table", "audience": "expert"}})
            replay = retry.json()["response"]["replay"]
            self.assertEqual(replay["files"], ["scope.txt"])
            self.assertEqual(replay["presentation"]["format"], "table")
            self.assertNotIn("instructions", replay["presentation"])
            self.assertTrue(retry.json()["temporary"])
            self.assertIn("expert", ask.call_args.args[0].instructions)
            user.post("/v1/ask", json={"question": "test", "answer_mode": "quick", "mode": "bm25"})
            self.assertEqual(ask.call_args.args[0].top_k, 3)
            self.assertEqual(ask.call_args.kwargs["mode"], "bm25")
            self.assertEqual(user.get(base).json()["preferences"]["answer_mode"], "deep")
            self.assertEqual(user.get("/v1/chats").json(), [])
            self.assertEqual(user.post(base + "/reset", json={"version": 1}).json()["version"], 2)
            user.post("/v1/ask", json={"question": "test"})
            self.assertEqual(ask.call_args.args[0].instructions, "")
            self.assertEqual(ask.call_args.args[0].answer_mode, "balanced")

    def test_preferences_rls_and_deletion(self):
        user = self.login(self.member)
        self.login(self.other)
        headers = {**POST, "X-DocGems-Account": str(self.member)}
        saved = user.post("/v1/preferences", headers=headers, json={"version": 0, "preferences": {}})
        self.assertEqual(saved.status_code, 200)
        with psycopg.connect(self.config["DATABASE_URL"]) as db:
            db.execute("SELECT set_config('docgems.account',%s,true)", (str(self.other),))
            self.assertIsNone(db.execute("SELECT user_id FROM docgems.user_preferences "
                                         "WHERE user_id=%s", (self.member,)).fetchone())
            self.assertEqual(db.execute("UPDATE docgems.user_preferences SET version=3 "
                                        "WHERE user_id=%s", (self.member,)).rowcount, 0)
        self.db.execute("DELETE FROM docgems.profiles WHERE id=%s", (self.member,))
        self.assertIsNone(self.db.execute("SELECT user_id FROM docgems.user_preferences "
                                         "WHERE user_id=%s", (self.member,)).fetchone())

    def test_persistent_worker(self):
        from rag_training.pipeline import RAGPipeline
        import base64
        import tempfile
        self.config.update(DOCGEMS_JOB_QUEUE="true", DOCGEMS_INDEX_WORKERS="0", DOCGEMS_TRASH_DAYS="7",
                           DOCGEMS_DOCUMENT_KEYS=base64.b64encode(os.urandom(32)).decode())
        def factory(path, **opts):
            return RAGPipeline(path, embedder=lambda _: [1., 0.], embedding_model="lab", **opts)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, self.config, clear=True), \
                patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch("rag_training.api.configured_pipeline", factory):
            user = self.login(self.owner)
            other = self.login(self.member)
            path = "/v1/documents"
            revision = user.get(path).json()["revision"]
            headers = {**POST, "X-DocGems-Account": str(self.owner), "X-Document-Upload": "1"}
            response = user.post(path+"/upload?revision="+revision, files={"files": ("lab.txt", b"Hello lab")},
                                 headers=headers)
            self.assertEqual(response.status_code, 202, response.text)
            workers = user.app.state.workers
            self.addCleanup(self.db.execute, "DELETE FROM docgems.document_jobs WHERE owner=%s", (str(self.owner),))
            row = workers.queue.claim()
            self.assertEqual(row["id"], response.json()["id"])
            self.assertIsNone(workers.queue.claim())
            self.assertEqual(other.get(path+"/activity").json()["jobs"], [])
            with patch.object(workers.queue, "failure", side_effect=AssertionError("Worker failed")):
                workers.process(row)
            self.assertEqual(user.get(path+"/job").json()["state"], "complete")
            self.assertNotIn(b"Hello lab", (Path(tmp)/str(self.owner)/"documents/lab.txt").read_bytes())
            headers.pop("X-Document-Upload")
            def change(action, **args):
                current = user.get(path).json()["revision"]
                result = user.post(path, headers=headers, json=dict(action=action, revision=current, **args))
                self.assertEqual(result.status_code, 202, result.text)
                with patch.object(workers.queue, "failure", side_effect=AssertionError("Mutation failed")):
                    workers.process(workers.queue.claim())
                self.assertEqual(user.get(path+"/job").json()["state"], "complete")
            change("delete", name="lab.txt")
            item = user.get(path+"/activity").json()["trash"][0]
            self.assertEqual(other.get(path+"/activity").json()["trash"], [])
            change("undelete", version=item["id"])
            self.assertEqual(user.get(path+"/activity").json()["trash"], [])
            self.assertEqual(user.get(path+"/download?name=lab.txt").content, b"Hello lab")
            self.assertEqual(other.get(path+"/download?name=lab.txt").status_code, 404)
            jobs = user.get("/admin/operations").json()["jobs"]
            mine = user.get(path+"/activity").json()["jobs"]
            self.assertEqual(len(mine), 3)
            self.assertTrue({j["id"] for j in mine}.issubset({j["id"] for j in jobs}))
            self.assertNotIn("lab.txt", str(jobs))
            user.headers.update(headers)
            notices = user.get("/v1/notifications").json()["items"]
            self.assertEqual(sum(n["kind"] == "complete" for n in notices), 3)
            self.assertNotIn("lab.txt", str(notices))

    def test_operations_permissions(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp) / "accounts"), \
                patch.dict(self.config, DOCGEMS_BACKUPS="true", DOCGEMS_MONITORING="false"):
            owner = self.login(self.owner)
            other = self.login(self.member)
            url = "/admin/operations"
            headers = {**POST, "X-DocGems-Account": str(self.owner)}
            self.assertEqual(other.get(url).status_code, 403)
            self.assertEqual(other.post(url + "/backup", json={}, headers={**POST, "X-DocGems-Account": str(self.member)}).status_code, 403)
            self.assertEqual(owner.get(url).status_code, 200)
            self.assertEqual(owner.post(url + "/limits", headers=headers, json={"warning": 99}).status_code, 422)
            self.assertEqual(owner.post(url + "/limits", headers=headers, json={"warning": 70}).status_code, 200)
            self.assertEqual(owner.get(url).json()["limits"]["warning"], 70)
            self.assertEqual(owner.post(url + "/backup", json={}, headers=headers).status_code, 200)
            self.assertTrue(owner.get(url).json()["requested"])
            owner.app.state.monitor.evaluate({"PostgreSQL": False}, {}, 0)
            timestamp = owner.get(url).json()["active"]["PostgreSQL"]["at"]
            self.assertEqual(owner.post(url + f"/acknowledge?name=PostgreSQL&at={timestamp}", json={}, headers=headers).status_code, 200)
            self.assertTrue(owner.get(url).json()["active"]["PostgreSQL"]["acknowledged"])

    def test_admin_storage_metadata_only(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            owner = self.login(self.owner)
            self.login(self.member)
            root = Path(tmp) / str(self.member) / "documents"
            root.mkdir(parents=True)
            (root / "confidential.txt").write_bytes(b"Private content")
            response = owner.get(f"/admin/users/{self.member}/usage")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["used"]["storage"], 15)
            self.assertEqual(response.json()["used"]["documents"], 1)
            self.assertNotIn("confidential", response.text)
            self.assertNotIn("Private content", response.text)

    def test_privacy_lifecycle(self):
        import io
        import json
        import pyzipper
        from rag_training import RAGPipeline

        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            user = self.login(self.member)
            other = self.login(self.other)
            headers = {**POST, "X-DocGems-Account": str(self.member)}
            base = "/v1/privacy"
            user.headers.update(headers)
            self.assertEqual(other.get(base, headers=headers).status_code, 401)
            for uid, content in [(self.member, "Owner data"), (self.other, "Other data")]:
                folder = Path(tmp) / str(uid) / "documents"
                folder.mkdir(parents=True)
                (folder / "contract.txt").write_text(content)
                RAGPipeline(folder.parent, embedder=lambda _: [1., 0.], embedding_model="test").index(folder)
            send = "/v1/chats/send"
            with patch("rag_training.api.RAGPipeline.ask", return_value=[]):
                chat = user.post(send, json={"question": "First", "action": "ask"}).json()["chat_id"]
                self.db.execute("UPDATE docgems.conversations SET updated_at=now()-interval '8 days' WHERE id=%s",
                                (chat,))
                change = {"acknowledge": True, "retention_days": 7, "history_enabled": False}
                preview = user.post(base+"/retention-preview", json={"retention_days": 7}).json()
                self.assertEqual(preview["count"], 1)
                self.assertEqual(user.post(base, json=change).status_code, 409)
                self.assertEqual(user.post(base, json=dict(change, preview_id=preview["preview_id"])).status_code, 200)
                self.assertTrue(user.get(base).json()["acknowledged"])
                self.assertIsNone(user.post(send, json={"question": "Temporary", "action": "ask"}).json()["chat_id"])
                self.assertEqual(user.get("/v1/chats").json(), [])
                self.assertEqual(user.post(base, json={**change, "history_enabled": True}).status_code, 200)
                user.post(send, json={"question": "Keep", "action": "ask"})
            self.assertEqual(user.post(base+"/export", json={"password": "short"}).status_code, 422)
            key = user.post("/v1/workspaces", json={"name": "Private workspace"}).json()["id"]
            folder = Path(tmp) / str(self.member) / "workspaces" / key / "documents"
            folder.mkdir()
            (folder / "contract.txt").write_bytes(b"Other workspace")
            password = "sample secret 1234"
            from rag_training.migrate_documents import libraries, migrate
            with patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="):
                migrate(libraries(Path(tmp).resolve()), apply=True)
                result = user.post(base+"/export", json={"password": password})
            self.assertEqual(result.status_code, 200)
            self.assertNotIn(b"contract.txt", result.content)
            with pyzipper.AESZipFile(io.BytesIO(result.content)) as data:
                with self.assertRaises(RuntimeError):
                    data.read("account.json")
                data.setpassword(password.encode())
                payload = json.loads(data.read("account.json"))
                self.assertEqual([t["question"] for t in payload["turns"]], ["Keep"])
                self.assertEqual(data.read("files/1"), b"Owner data")
                self.assertEqual(data.read("files/2"), b"Other workspace")
                self.assertEqual(payload["library"]["files/2"]["workspace"], key)
                self.assertEqual(payload["workspaces"][key]["name"], "Private workspace")
                self.assertNotIn("digest", payload["sessions"][0])
            self.assertEqual(user.post(base+"/chats/clear", json={"confirmation": "DELETE CHATS"}).json()["removed"], 1)
            self.assertEqual(user.post(base+"/delete", json={"confirmation": "DELETE CHATS"}).status_code, 422)
            self.assertEqual(user.post(base+"/delete", json={"confirmation": "DELETE ACCOUNT"}).status_code, 503)
            self.assertEqual(user.get("/auth/me").status_code, 200)
            self.assertTrue((Path(tmp)/str(self.member)/"active.json").exists())
            self.config["SUPABASE_SECRET_KEY"] = "sb_secret_test"
            user = self.login(self.member)
            user.headers.update(headers)
            with patch("rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=200)):
                result = user.post(base+"/delete", json={"confirmation": "DELETE ACCOUNT"})
            self.assertEqual(result.json(), {"cleanup_pending": False})
            self.assertFalse((Path(tmp)/str(self.member)).exists())
            self.assertTrue((Path(tmp)/str(self.other)/"active.json").exists())
            self.assertEqual(other.get("/auth/me").status_code, 200)
            for table in ("sessions", "conversations", "turns", "daily_usage"):
                self.assertFalse(self.db.execute(f"SELECT 1 FROM docgems.{table} WHERE user_id=%s",
                                                 (self.member,)).fetchone())
            self.assertFalse(self.db.execute("SELECT 1 FROM docgems.profiles WHERE id=%s", (self.member,)).fetchone())

    def test_maintenance_delete_does_not_queue_auth(self):
        user = self.login(self.member)
        user.headers.update({**POST, "X-DocGems-Account": str(self.member)})
        self.assertFalse(user.get("/v1/privacy").json()["deletion_enabled"])
        self.db.execute("DELETE FROM docgems.profiles WHERE id=%s", (self.member,))
        self.assertIsNone(self.db.execute("SELECT 1 FROM docgems.account_deletions WHERE user_id=%s",
                                          (self.member,)).fetchone())

    def test_deletion_retry_and_registration(self):
        from rag_training.privacy import Privacy
        from rag_training.accounts import Accounts
        from unittest.mock import Mock
        email = f"{self.member}@example.org"
        secret = "sb_secret_fixture"
        self.config["SUPABASE_SECRET_KEY"] = secret
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            user = self.login(self.member)
            folder = Path(tmp) / str(self.member)
            folder.mkdir(exist_ok=True)
            (folder / "example").write_text("private")
            with patch("rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=503)):
                result = self.post_pending_deletion(user, headers={**POST, "X-DocGems-Account": str(self.member)},
                                   json={"confirmation": "DELETE ACCOUNT"})
            self.assertEqual(result.json(), {"cleanup_pending": True})
            self.assertFalse(folder.exists())
            self.assertEqual(user.get("/auth/me").status_code, 401)
            remove = Mock(return_value=True)
            accounts = Accounts(self.config["DATABASE_URL"], {email}, None, delete_identity=remove)
            worker = Privacy(accounts, {}, None)
            worker.root = Path(tmp)
            with self.assertRaises(HTTPException) as blocked:
                accounts.sign_in(self.other, email, 60)
            self.assertEqual(blocked.exception.status_code, 409)
            with patch("shutil.rmtree", side_effect=AssertionError("already removed")):
                worker.retry_deletions()
                worker.retry_deletions()
            remove.assert_called_once_with(self.member)
            with self.assertRaises(HTTPException):
                accounts.sign_in(self.member, email, 60)
            fresh = accounts.profile(accounts.sign_in(self.other, email, 60))
            self.assertEqual(fresh["role"], "user")
            self.assertEqual(self.db.execute("SELECT attempts,email_digest FROM docgems.account_deletions "
                                             "WHERE user_id=%s", (self.member,)).fetchone(), (2, None))

    def test_disk_retry_skips_completed_auth(self):
        from rag_training.privacy import Privacy
        from rag_training.accounts import Accounts
        from unittest.mock import Mock
        self.config["SUPABASE_SECRET_KEY"] = "sb_secret_fixture"
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            user = self.login(self.member)
            folder = Path(tmp) / str(self.member)
            folder.mkdir(exist_ok=True)
            with patch("shutil.rmtree", side_effect=PermissionError), patch(
                    "rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=204)):
                result = self.post_pending_deletion(user, headers={**POST, "X-DocGems-Account": str(self.member)},
                                   json={"confirmation": "DELETE ACCOUNT"})
            self.assertEqual(result.json(), {"cleanup_pending": True})
            remove = Mock()
            worker = Privacy(Accounts(self.config["DATABASE_URL"], set(), None, delete_identity=remove), {}, None)
            worker.root = Path(tmp)
            self.assertTrue(worker.cleanup(self.member))
            self.assertFalse(folder.exists())
            remove.assert_not_called()

    def test_database_delete_is_scoped(self):
        from rag_training.accounts import digest
        first = self.login(self.member)
        self.login(self.other)
        with psycopg.connect(self.config["DATABASE_URL"]) as db:
            self.assertEqual(db.execute("DELETE FROM docgems.profiles WHERE id=%s", (self.member,)).rowcount, 0)
            db.execute("SELECT set_config('docgems.delete_session',%s,true)", (digest(first.cookies[COOKIE]),))
            self.assertEqual(db.execute("DELETE FROM docgems.profiles WHERE id=%s", (self.other,)).rowcount, 0)

    def test_retention_defaults_and_expiry(self):
        user = self.login(self.member)
        user.headers.update({**POST, "X-DocGems-Account": str(self.member)})
        self.assertEqual(user.get("/v1/privacy").json()["retention_days"], 90)
        self.config["DEFAULT_CHAT_RETENTION_DAYS"] = "17"
        self.login(self.member)
        self.assertEqual(user.get("/v1/privacy").json()["retention_days"], 90)
        other = self.login(self.other)
        other.headers.update({**POST, "X-DocGems-Account": str(self.other)})
        self.assertEqual(other.get("/v1/privacy").json()["retention_days"], 17)
        self.db.execute("INSERT INTO docgems.conversations(id,user_id,title) VALUES (%s,%s,'sample')",
                        (uuid4(), self.other))
        from datetime import datetime
        row = other.get("/v1/chats").json()[0]
        elapsed = datetime.fromisoformat(row["expires_at"]) - datetime.fromisoformat(row["updated_at"])
        self.assertEqual(elapsed.days, 17)
        change = dict(acknowledge=True, history_enabled=False, retention_days=0)
        self.assertEqual(other.post("/v1/privacy", json=change).status_code, 200)
        self.assertIsNone(other.get("/v1/chats").json()[0]["expires_at"])

    def test_retention_preview_all_workspaces(self):
        user = self.login(self.member)
        self.login(self.other)
        user.headers.update({**POST, "X-DocGems-Account": str(self.member)})
        url = "/v1/privacy/retention-preview"
        for owner, workspace in [(self.member, "default"), (self.member, str(uuid4())), (self.other, "default")]:
            self.db.execute("INSERT INTO docgems.conversations(id,user_id,title,workspace,updated_at,pinned,archived) "
                            "VALUES (%s,%s,'old',%s,now()-interval '20 days',true,true)", (uuid4(), owner, workspace))
        self.assertEqual(user.post(url, json={"retention_days": 3651}).status_code, 422)
        self.assertEqual(user.post(url, json={"retention_days": 0}).json()["count"], 0)
        preview = user.post(url, json={"retention_days": 7}).json()
        self.assertEqual(preview["count"], 2)
        self.assertEqual(len(user.get("/v1/chats").json()), 1)
        change = dict(retention_days=7, history_enabled=True, acknowledge=False, preview_id=preview["preview_id"])
        # A replacement chat must invalidate confirmation even when the count is unchanged.
        self.db.execute("UPDATE docgems.conversations SET id=%s WHERE user_id=%s AND workspace='default'",
                        (uuid4(), self.member))
        self.assertEqual(user.post("/v1/privacy", json=change).status_code, 409)
        self.db.execute("UPDATE docgems.conversations SET updated_at=now() WHERE user_id=%s AND workspace='default'",
                        (self.member,))
        self.assertEqual(user.post("/v1/privacy", json=change).status_code, 409)
        self.assertEqual(user.get("/v1/privacy").json()["retention_days"], 90)
        change["preview_id"] = user.post(url, json={"retention_days": 7}).json()["preview_id"]
        self.assertEqual(user.post("/v1/privacy", json=change).status_code, 200)
        self.assertEqual(self.db.execute("SELECT count(*) FROM docgems.conversations WHERE user_id IN (%s,%s)",
                                         (self.member, self.other)).fetchone()[0], 2)

    def test_retention_sweep(self):
        from rag_training.accounts import Accounts
        from rag_training.privacy import Privacy
        for uid in (self.member, self.other):
            self.login(uid)
            self.db.execute("INSERT INTO docgems.conversations(id,user_id,title,updated_at) "
                            "VALUES (%s,%s,'old',now()-interval '30 days')", (uuid4(), uid))
        self.db.execute("UPDATE docgems.profiles SET retention_days=7 WHERE id=%s", (self.member,))
        Privacy(Accounts(self.config["DATABASE_URL"], set(), None), {}, None).purge()
        owners = self.db.execute("SELECT user_id FROM docgems.conversations WHERE user_id IN (%s,%s)",
                                 (self.member, self.other)).fetchall()
        self.assertEqual(owners, [(self.other,)])

    def test_session_controls_and_last_admin(self):
        owner = self.login(self.owner)
        first = self.login(self.member)
        second = self.login(self.member)
        headers = {**POST, "X-DocGems-Account": str(self.member)}
        first.headers.update(headers)
        base = "/v1/privacy"
        rows = first.get(base).json()["sessions"]
        self.assertEqual(len(rows), 2)
        sid = next(row["session_id"] for row in rows if not row["current"])
        self.assertEqual(first.post(f"{base}/sessions/{sid}/revoke", json={}).status_code, 200)
        self.assertEqual(second.get("/auth/me").status_code, 401)
        event = first.get("/auth/history").json()[0]
        self.assertEqual(event["action"], "session_revoked")
        self.assertEqual(event["details"]["reason"], "device_revoked")
        self.assertGreaterEqual(event["details"]["duration_seconds"], 0)
        self.assertEqual(owner.post(base+"/delete", headers={**POST, "X-DocGems-Account": str(self.owner)},
                                    json={"confirmation": "DELETE ACCOUNT"}).status_code, 409)
        self.db.execute("UPDATE docgems.sessions SET created_at=now()-interval '20 minutes' WHERE user_id=%s",
                        (self.member,))
        self.assertEqual(first.post(base+"/delete", json={"confirmation": "DELETE ACCOUNT"}).status_code, 403)
        self.assertEqual(first.get("/auth/me").status_code, 200)

    def test_audit_alias_migration(self):
        owner = self.login(self.owner)
        retired = uuid4()
        # Simulate a record predating migration 010 with an already-deleted target.
        event = self.db.execute("INSERT INTO docgems.audit_logs(actor,target,action,outcome) "
                                "VALUES (%s,%s,'legacy','allowed') RETURNING id",
                                (self.owner, retired)).fetchone()[0]
        self.db.execute("UPDATE docgems.audit_logs SET actor=%s,target=%s,pseudonymized=false WHERE id=%s",
                        (self.owner, retired, event))
        self.assertNotIn(event, [r["id"] for r in owner.get("/admin/audit").json()])
        migration = Path("migrations/010_privacy_administration.sql").read_text()
        self.db.execute(migration)
        row = owner.get("/admin/audit").json()[0]
        self.assertEqual(row["id"], event)
        self.assertNotIn(str(self.owner), str(row))
        self.assertNotIn(str(retired), str(row))
        self.assertNotEqual(row["actor"], row["target"])
        self.db.execute(migration)
        self.assertEqual(owner.get("/admin/audit").json()[0], row)
        self.login(self.owner)
        recent = owner.get("/admin/audit").json()[0]
        self.assertEqual(recent["actor"], row["actor"])
        self.assertEqual(recent["target"], row["actor"])
        self.assertNotIn(row["actor"], owner.get("/admin/users").text)
        with psycopg.connect(self.config["DATABASE_URL"]) as db:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("DELETE FROM docgems.audit_logs WHERE id=%s", (event,))

    def test_privacy_dashboard_and_retry(self):
        from rag_training.accounts import digest
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            self.config["SUPABASE_SECRET_KEY"] = "sb_secret_test"
            owner, user = self.login(self.owner), self.login(self.member)
            self.login(self.other)
            self.db.execute("UPDATE docgems.profiles SET role='admin' WHERE id=%s", (self.other,))
            admin = self.login(self.other)
            base = "/admin/privacy"
            for client in (user, admin):
                self.assertEqual(client.get(base).status_code, 403)
            self.assertIn('id="privacy"', owner.get("/admin").text)
            headers = {**POST, "X-DocGems-Account": str(self.member)}
            with patch("rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=503)):
                result = self.post_pending_deletion(user, headers=headers, json={"confirmation": "DELETE ACCOUNT"})
            self.assertEqual(result.json(), {"cleanup_pending": True})
            self.db.execute("UPDATE docgems.account_deletions SET requested_at=now()-interval '2 days' "
                            "WHERE user_id=%s", (self.member,))
            dashboard = owner.get(base).json()
            self.assertGreaterEqual(dashboard["overdue"], 1)
            self.assertGreaterEqual(dashboard["auth_pending"], 1)
            self.assertNotIn(str(self.member), str(dashboard))
            self.assertNotIn("email_digest", str(dashboard))
            self.assertNotIn("sb_secret", str(dashboard))
            job_id = self.db.execute("SELECT job_id FROM docgems.account_deletions WHERE user_id=%s",
                                     (self.member,)).fetchone()[0]
            job = next(j for j in dashboard["jobs"] if j["job_id"] == str(job_id))
            self.assertTrue(job["files_done"])
            self.assertFalse(job["auth_done"])
            self.assertTrue(job["last_attempt_at"])
            retry = f"{base}/cleanup/{job_id}/retry"
            self.assertEqual(admin.post(retry, json={}, headers={**POST, "X-DocGems-Account": str(self.other)}).status_code, 403)
            self.assertEqual(owner.post(retry, json={}, headers=headers).status_code, 401)
            headers["X-DocGems-Account"] = str(self.owner)
            self.db.execute("UPDATE docgems.sessions SET created_at=now()-interval '16 minutes' WHERE digest=%s",
                            (digest(owner.cookies[COOKIE]),))
            self.assertEqual(owner.post(retry, json={}, headers=headers).status_code, 403)
            owner = self.login(self.owner)
            with patch("rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=204)) as send:
                self.assertEqual(owner.post(retry, json={}, headers=headers).json(), {"cleanup_pending": False})
                self.assertEqual(owner.post(retry, json={}, headers=headers).status_code, 404)
                send.assert_called_once()
            self.assertNotIn(str(job_id), owner.get(base).text)
            self.assertEqual(owner.get("/admin/audit").json()[0]["action"], "retry_account_cleanup")

    def test_local_model_management(self):
        from rag_training import local_ai, model_management as models
        self.addCleanup(models._active_embedding.cache_clear)
        owner, member = self.login(self.owner), self.login(self.member)
        path = "/admin/models"
        data = {"approved": {"test:1": "digest"}, "generation": "test:1", "vision": "",
                "embedding": local_ai.BGE, "revision": 0}
        headers = {**POST, "X-DocGems-Account": str(self.owner)}
        with TemporaryDirectory() as tmp, patch.object(models, "POLICY", Path(tmp) / "policy.json"), patch.object(
                models, "tags", return_value={"test:1": {"digest": "digest"}}), patch.object(
                models, "capabilities", return_value=["completion"]):
            self.assertEqual(member.get(path).status_code, 403)
            self.assertEqual(member.post(path, json=data, headers={
                **POST, "X-DocGems-Account": str(self.member)}).status_code, 403)
            self.assertEqual(owner.post(path, json=data, headers=POST).status_code, 401)
            self.assertEqual(owner.post(path, json=data, headers=headers).status_code, 200)
            self.assertEqual(owner.post(path, json=data, headers=headers).status_code, 409)
            self.assertTrue(owner.get(path).json()["models"][0]["approved"])
            self.assertEqual(member.get("/v1/models").json(), {"models": []})
            data.update(revision=1, routing=dict(enabled=True, allow_selection=True,
                                                 preferred={"quick": "missing"}))
            self.assertEqual(owner.post(path, json=data, headers=headers).status_code, 422)
            data["routing"]["preferred"]["quick"] = "test:1"
            self.assertEqual(owner.post(path, json=data, headers=headers).status_code, 200)
            self.assertEqual(member.get("/v1/models").json(), {"models": ["test:1"]})
            self.assertEqual(member.post("/v1/ask", json={"question": "Who?", "local_model": "other"},
                                         headers=POST).status_code, 422)
            with patch.object(models, "call", return_value={"message": {"content": "OK"}}) as call:
                result = owner.post(path + "/test", json={"model": "test:1"}, headers=headers)
                self.assertIn("elapsed_ms", result.json())
                self.assertEqual(call.call_args.args[1]["messages"][0]["content"], "Reply with OK.")
            self.assertEqual(owner.post(path + "/test", json={
                "model": "test:1", "prompt": "private"}, headers=headers).status_code, 422)

    def test_sign_out_all_browsers(self):
        first, other, second = map(self.login, (self.owner, self.member, self.owner))
        info = first.get("/auth/session").json()
        self.assertEqual(info["role"], "super_admin")
        self.assertGreater(info["expires_in"], 0)
        self.assertEqual(set(info), {"display_name", "role", "id", "session_id", "expires_in", "sign_in_alert", "unread"})
        headers = {**POST, "X-DocGems-Account": str(self.owner), "X-DocGems-Session": info["session_id"]}
        for route in ("/auth/logout", "/auth/logout-all"):
            self.assertEqual(second.post(route, headers=headers, json={}).status_code, 409)
        self.assertEqual(other.post("/auth/logout-all", headers=headers, json={}).status_code, 401)
        self.assertEqual(first.post("/auth/logout-all", headers=headers, json={}).status_code, 200)
        self.assertEqual(first.get("/auth/session").status_code, 401)
        self.assertEqual(second.get("/admin/overview").status_code, 401)
        self.assertEqual(other.get("/auth/session").status_code, 200)
        self.assertEqual(other.get("/auth/session").headers["cache-control"], "no-store")
        history = self.login(self.owner).get("/auth/history", headers={"X-DocGems-Account": str(self.owner)})
        ended = [r for r in history.json() if r["action"] == "logout_all"]
        self.assertEqual(len(ended), 2)
        self.assertTrue(all("duration_seconds" in r["details"] for r in ended))

    def test_audit_search_history_export_and_lookup(self):
        import io
        from openpyxl import load_workbook
        owner, member = self.login(self.owner), self.login(self.member)
        headers = {**POST, "X-DocGems-Account": str(self.owner)}
        personal = {**POST, "X-DocGems-Account": str(self.member)}
        path = "/admin/audit"
        self.assertEqual(member.get(path).status_code, 403)
        self.assertEqual(member.get("/auth/history", headers=headers).status_code, 401)
        recent = member.get("/auth/history", headers=personal).json()
        self.assertEqual(len(recent), 1)
        self.assertNotIn("actor", recent[0])
        self.assertNotIn("network", recent[0]["details"])
        alias = owner.get(path + "?event=login&outcome=allowed").json()[0]["target"]
        self.assertNotEqual(alias, str(self.member))
        lookup = path + "/identity/" + alias
        self.assertEqual(member.post(lookup, headers=personal, json={}).status_code, 403)
        found = owner.post(lookup, headers=headers, json={}).json()
        self.assertEqual(found["email"], f"{self.member}@example.org")
        self.assertEqual(owner.get(path + "?event=audit_identity&alias=" + alias).json()[0]["outcome"], "allowed")
        self.assertEqual(owner.get(path + "?start=2030-01-01&end=2020-01-01").status_code, 422)
        for kind in ("csv", "xlsx"):
            res = owner.post(path + "/export?kind=" + kind + "&event=login&alias=" + alias,
                             headers=headers, json={})
            self.assertEqual(res.status_code, 200, res.content[:100])
            if kind == "csv":
                self.assertIn(alias, res.text)
                self.assertNotIn(str(self.member), res.text)
            else:
                sheet = load_workbook(io.BytesIO(res.content)).active
                self.assertEqual(sheet.max_row, 2)
                self.assertEqual(sheet["E2"].value, alias)
        self.db.execute("UPDATE docgems.sessions SET created_at=now()-interval '20 minutes' WHERE user_id=%s",
                        (self.owner,))
        self.assertEqual(owner.post(lookup, headers=headers, json={}).status_code, 403)

    def test_audit_expiry_retention_and_alerts(self):
        from rag_training.accounts import Accounts
        from rag_training.privacy import Privacy
        accounts = Accounts(self.config["DATABASE_URL"], {f"{self.other}@example.org"}, None)
        owner = self.login(self.owner)
        owner.get("/auth/callback?code=never-store-this")
        latest = owner.get("/admin/audit?event=login&outcome=denied").json()[0]
        self.assertNotIn("never-store-this", str(latest))
        self.assertEqual(latest["details"]["reason"], "failed")
        for _ in range(4):
            accounts.failed_login("failed", {})
        self.assertTrue(owner.get("/admin/audit?alerts=true&outcome=denied").json())
        accounts.sign_in(self.other, f"{self.other}@example.org", -1)
        service = Privacy(accounts, {}, None)
        service.purge_audit()
        rows = owner.get("/admin/audit?event=session_expired").json()
        self.assertEqual(rows[0]["details"]["reason"], "expired")
        self.assertEqual(rows[0]["details"]["duration_seconds"], 0)
        self.db.execute("UPDATE docgems.audit_logs SET occurred_at=now()-interval '31 days' WHERE id=%s",
                        (rows[0]["id"],))
        accounts.audit_days = 30
        service.purge_audit()
        self.assertIsNone(self.db.execute("SELECT id FROM docgems.audit_logs WHERE id=%s",
                                         (rows[0]["id"],)).fetchone())

    def test_admin_portal(self):
        owner, member, other = map(self.login, (self.owner, self.member, self.other))
        path = f"/admin/users/{self.member}"
        for route in ("/admin", "/admin/overview", path + "/usage"):
            self.assertEqual(member.get(route).status_code, 403)
            self.assertEqual(owner.get(route).status_code, 200)
        forbidden = member.get("/admin", headers={"Accept": "text/html"})
        self.assertEqual(forbidden.status_code, 403)
        self.assertIn("Access denied", forbidden.text)
        self.assertNotIn("modelPanel", forbidden.text)
        self.assertIn("Admin portal", owner.get("/admin").text)
        found = owner.get("/admin/users", params={"search": str(self.member)}).json()
        self.assertEqual([r["id"] for r in found], [str(self.member)])
        self.assertEqual(owner.get("/admin/users", params={"search": "%"}).json(), [])
        endpoint = path + "/limits"
        settings = {"plan": "premium", "daily": 3, "documents": 8, "storage_mb": 12}
        self.assertEqual(member.post(endpoint, headers=POST, json=settings).status_code, 403)
        self.assertEqual(owner.post(f"/admin/users/{self.owner}/limits", headers=POST, json={}).status_code, 403)
        self.assertEqual(owner.post(endpoint, json=settings).status_code, 403)
        for change in ({"daily": False}, {"monthly": 0}, {"plan": "invalid"}, {"role": "admin"}):
            self.assertEqual(owner.post(endpoint, headers=POST, json=change).status_code, 422)
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            # Populate a cached pipeline before the change.
            self.assertEqual(member.get("/v1/usage").json()["limits"]["plan"], "free")
            self.assertEqual(owner.post(endpoint, headers=POST, json=settings).status_code, 200)
            limits = member.get("/v1/usage").json()["limits"]
            self.assertEqual(limits, dict(plan="premium", daily=3, monthly=10000, documents=8, storage=12<<20))
            self.assertEqual(owner.get(path + "/usage").json()["limits"], limits)
            self.assertEqual(owner.post(endpoint, headers=POST, json={}).status_code, 200)
            self.assertEqual(member.get("/v1/usage").json()["limits"]["plan"], "free")
        self.assertEqual(owner.post(path + "/role", headers=POST, json={"role": "admin"}).status_code, 200)
        admin = self.login(self.member)
        self.assertEqual(admin.post(f"/admin/users/{self.other}/limits", headers=POST, json=settings).status_code, 200)
        self.assertEqual(admin.post(f"/admin/users/{self.owner}/limits", headers=POST, json=settings).status_code, 403)
        logs = owner.get("/admin/audit").json()
        self.assertEqual({r["outcome"] for r in logs if r["action"].startswith("limits:")}, {"allowed", "denied"})

    def test_access_lifecycle(self):
        owner, user, other = map(self.login, (self.owner, self.member, self.other))
        self.assertEqual(user.get("/auth/me").json()["role"], "user")
        self.assertEqual(owner.get("/auth/me").json()["role"], "super_admin")
        self.assertEqual(user.get("/admin/users").status_code, 403)
        self.assertEqual(user.get("/ready").status_code, 503)
        self.assertEqual(user.post("/auth/me", headers=POST, json={"role": "admin"}).status_code, 422)
        self.assertEqual(user.post("/auth/me", headers=POST, json={"display_name": "New"}).status_code, 200)
        route = f"/admin/users/{self.member}/role"
        self.assertEqual(user.post(route, headers=POST, json={"role": "admin"}).status_code, 403)
        self.assertEqual(owner.post(route, headers=POST, json={"role": "admin"}).status_code, 200)
        self.assertEqual(user.get("/auth/me").status_code, 401)
        admin = self.login(self.member)
        self.assertEqual(admin.get("/auth/me").json()["display_name"], "New")
        self.assertEqual(admin.get("/admin/users").status_code, 200)
        self.assertEqual(admin.post(f"/admin/users/{self.owner}/status", headers=POST,
                                    json={"active": False}).status_code, 403)
        status = f"/admin/users/{self.other}/status"
        self.assertEqual(admin.post(status, headers=POST, json={"active": False}).status_code, 200)
        self.assertEqual(other.get("/auth/me").status_code, 401)
        self.assertEqual(admin.post(status, headers=POST, json={"active": True}).status_code, 200)
        self.assertEqual(other.get("/auth/me").status_code, 401)
        self.assertIn("denied", {r["outcome"] for r in owner.get("/admin/audit").json()})
        self.assertEqual(owner.post("/auth/logout", headers=POST, json={}).status_code, 200)
        self.assertEqual(owner.get("/auth/me").status_code, 401)

    def test_personal_index_and_session_limits(self):
        from tempfile import TemporaryDirectory
        from rag_training import RAGPipeline

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for uid, word in [(self.owner, "Orchid"), (self.member, "Clover")]:
                files = root / str(uid)
                files.mkdir()
                (files / "same.txt").write_text("Policy " + word)
                rag = RAGPipeline(files / ".index", embedder=lambda _: [1., 0.], embedding_model="test")
                rag.index(files)

            def personal(path, **options):
                return RAGPipeline(root / path.name / ".index", embedding_model="test", **options)

            user = self.login(self.member)
            with patch("rag_training.api.RAGPipeline", side_effect=personal):
                for c, word in [(user, "Clover"), (self.login(self.owner), "Orchid")]:
                    result = c.post("/v1/retrieve", headers=POST, json={"question": "policy", "mode": "bm25"})
                    self.assertEqual([p["text"] for p in result.json()], ["Policy " + word])
            for _ in range(3):
                self.login(self.member)
            self.assertEqual(user.get("/auth/me").status_code, 401)

    def test_comparison_workspace_and_usage(self):
        from rag_training import RAGPipeline
        self.config.update(FREE_DAILY_QUESTIONS="1")
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            user = self.login(self.member)
            user.headers.update(POST)
            root = Path(tmp) / str(self.member)
            key = user.post("/v1/workspaces", json={"name": "Projects"}).json()["id"]
            for folder, value in [(root, "General"), (root / "workspaces" / key, "Project")]:
                docs = folder / "documents"
                docs.mkdir(parents=True)
                (docs / "a.txt").write_text("Office: " + value)
                (docs / "b.txt").write_text("Office: Branch")
                RAGPipeline(folder, embedder=lambda _: [1., 0.], embedding_model="test").index(docs)
            endpoint = "/v1/documents/analyze"
            args = dict(files=["a.txt", "b.txt"], task="matrix")
            user.headers["X-DocGems-Workspace"] = key
            with patch("rag_training.api.RAGPipeline", side_effect=lambda path, **kw:
                       RAGPipeline(path, embedding_model="test", **kw)), patch(
                    "rag_training.intelligence._groq_json") as model:
                result = user.post(endpoint, json=args)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertIn("Project", result.text)
                self.assertNotIn("General", result.text)
                model.assert_not_called()
                del user.headers["X-DocGems-Workspace"]
                self.assertEqual(user.post(endpoint, json=args).status_code, 429)

    def test_analysis_workspace_and_usage(self):
        from rag_training import RAGPipeline
        self.config.update(FREE_DAILY_QUESTIONS="1")
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)):
            user = self.login(self.member)
            user.headers.update(POST)
            root = Path(tmp) / str(self.member)
            # Creating the workspace also initializes the default pipeline. Match both test indexes.
            with patch("rag_training.api.RAGPipeline", side_effect=lambda path, **kw:
                       RAGPipeline(path, embedding_model="test", **kw)):
                key = user.post("/v1/workspaces", json={"name": "Projects"}).json()["id"]
            for folder, value in [(root, "General"), (root / "workspaces" / key, "Project")]:
                docs = folder / "documents"
                docs.mkdir(parents=True)
                (docs / "same.csv").write_text(value)
                RAGPipeline(folder, embedder=lambda _: [1., 0.], embedding_model="test").index(docs)
            endpoint = "/v1/documents/analyze"
            args = dict(files=["same.csv"], task="summary")
            user.headers["X-DocGems-Workspace"] = key
            with patch("rag_training.api.RAGPipeline", side_effect=lambda path, **kw:
                       RAGPipeline(path, embedding_model="test", **kw)), patch(
                    "rag_training.intelligence._groq_json", return_value={"items": []}) as model:
                result = user.post(endpoint, json=args)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertIn("Project", model.call_args.args[1])
                self.assertNotIn("General", model.call_args.args[1])
                import io
                from docx import Document
                export = dict(args, task="report", export_format="docx")
                def report_text():
                    response = user.post(endpoint, json=export)
                    if response.status_code != 200:
                        self.fail(response.text)
                    return " ".join(p.text for p in Document(io.BytesIO(response.content)).paragraphs)
                project = report_text()
                self.assertIn("Project", project)
                self.assertNotIn("General", project)
                del user.headers["X-DocGems-Workspace"]
                personal = report_text()
                self.assertIn("General", personal)
                self.assertNotIn("Project", personal)
                self.assertEqual(user.post(endpoint, json=args).status_code, 429)
                self.assertEqual(model.call_count, 1)
                result = user.post(endpoint, json={**args, "task": "tables"})
                self.assertEqual(result.json()["tables"][0]["rows"], [["General"]])
                self.assertEqual(user.get("/v1/usage").json()["used"]["daily"], 1)

    def test_shared_question_budget(self):
        from rag_training.runtime import event

        def generate(*args, **kwargs):
            event("usage", provider="Groq", total_tokens=13, input_tokens=10, output_tokens=3)
            event("usage", provider="Local", total_tokens=7)
            return []

        self.config.update(FREE_DAILY_QUESTIONS="2", FREE_MONTHLY_QUESTIONS="5")
        user = self.login(self.member)
        other = self.login(self.other)
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch(
                "rag_training.api.RAGPipeline.ask", side_effect=generate):
            query = {"question": "policy"}
            self.assertEqual(user.post("/v1/chats/send", headers=POST, json={**query, "action": "ask"}).status_code, 200)
            self.assertEqual(user.post("/v1/ask", headers=POST, json=query).status_code, 200)
            self.assertEqual(user.post("/v1/retrieve", headers=POST, json=query).status_code, 429)
            stats = user.get("/v1/usage").json()
            self.assertEqual(stats["used"]["daily"], 2)
            self.assertEqual(stats["used"]["tokens"], 40)
            self.assertEqual(stats["warnings"], ["daily"])
            self.assertEqual(other.get("/v1/usage").json()["used"]["monthly"], 0)
            self.assertEqual(self.login(self.member).post("/v1/ask", headers=POST, json=query).status_code, 429)

    def test_usage_rollover_and_indexing(self):
        from datetime import datetime, timezone
        from rag_training.accounts import Accounts
        from rag_training.runtime import event
        from rag_training.usage import Usage

        self.login(self.member)
        accounts = Accounts(self.config["DATABASE_URL"], set(), None)
        meter = Usage(accounts, str(self.member), {"daily": 1, "monthly": 2})
        with patch("rag_training.usage.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 30, tzinfo=timezone.utc)
            meter.run(event, "usage", provider="Local", total_tokens=100)
            meter.run(lambda: None, question=True)
            clock.now.return_value = datetime(2026, 12, 31, tzinfo=timezone.utc)
            self.assertEqual(meter.counters()[0], {"daily": 0, "monthly": 1, "tokens": 100})
            meter.run(lambda: None, question=True)
            clock.now.return_value = datetime(2027, 1, 1, tzinfo=timezone.utc)
            self.assertEqual(meter.counters()[0], {"daily": 0, "monthly": 0, "tokens": 0})

    def test_concurrent_monthly_limit(self):
        from concurrent.futures import ThreadPoolExecutor
        self.config.update(FREE_DAILY_QUESTIONS="10", FREE_MONTHLY_QUESTIONS="1")
        clients = [self.login(self.member), self.login(self.member)]
        with patch("rag_training.api.RAGPipeline.retrieve", return_value=[]), ThreadPoolExecutor(2) as workers:
            def send(c):
                return c.post("/v1/retrieve", headers=POST, json={"question": "policy"}).status_code
            self.assertEqual(sorted(workers.map(send, clients)), [200, 429])

    def test_workspace_chats(self):
        with TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)), patch(
                "rag_training.api.RAGPipeline.ask", return_value=[]):
            user = self.login(self.member)
            user.headers.update(POST)
            query = {"question": "Private notes", "action": "ask"}
            original = user.post("/v1/chats/send", json=query).json()
            key = user.post("/v1/workspaces", json={"name": "Reviews"}).json()["id"]
            user.headers["X-DocGems-Workspace"] = key
            path = "/v1/chats/" + original["chat_id"]
            self.assertEqual(user.get(path).status_code, 404)
            self.assertEqual(user.get("/v1/chats").json(), [])
            self.assertEqual(user.post(path + "/branch", json={"turn_id": original["turn_id"]}).status_code, 404)
            self.assertEqual(user.post(path + "/turns/" + str(original["turn_id"]) + "/feedback",
                                       json={"feedback": 1}).status_code, 404)
            self.assertEqual(user.post(path + "/delete", json={}).status_code, 404)
            new = user.post("/v1/chats/send", json=query).json()
            self.assertEqual(user.get("/v1/chats").json()[0]["id"], new["chat_id"])
            del user.headers["X-DocGems-Workspace"]
            self.assertEqual([c["id"] for c in user.get("/v1/chats").json()], [original["chat_id"]])

    def test_encrypted_chats_and_rotation(self):
        import base64
        from contextlib import contextmanager
        from psycopg.rows import dict_row
        from rag_training.accounts import Accounts, digest
        from rag_training.database_crypto import DatabaseCrypto, DocumentKeyError
        from rag_training.migrate_database import convert

        # Exercise conversion without changing encryption mode for other test cases.
        old = base64.b64encode(os.urandom(32)).decode()
        new = base64.b64encode(os.urandom(32)).decode()
        self.login(self.member)
        with psycopg.connect(self.config["DATABASE_URL"], row_factory=dict_row) as db, db.transaction(force_rollback=True):
            with patch.dict(os.environ, {"DOCGEMS_DATABASE_KEYS": old}, clear=True):
                crypto = DatabaseCrypto()
            total, changed = convert(db, crypto)
            self.assertGreater(total, 0)
            self.assertEqual(total, changed)
            with self.assertRaises(DocumentKeyError):
                convert(db, crypto, verify=True)
            convert(db, crypto, apply=True)
            self.assertEqual(convert(db, crypto, verify=True), (total, 0))
            self.config["DOCGEMS_DATABASE_KEYS"] = old

            @contextmanager
            def scoped(accounts):
                with db.transaction():
                    accounts.crypto.check(db)
                    yield db

            with (TemporaryDirectory() as tmp, patch("rag_training.api.ACCOUNT_ROOT", Path(tmp)),
                  patch.object(Accounts, "connection", scoped)):
                self.test_saved_chats()
                user = self.login(self.member)
                self.assertEqual(user.post("/auth/me", headers=POST, json={"display_name": "Secret Name"}).status_code, 200)
                headers = {**POST, "X-DocGems-Account": str(self.member)}
                saved = user.post("/v1/preferences", headers=headers, json={
                    "version": 0, "preferences": {"instructions": "Use plain English."}})
                self.assertEqual(saved.status_code, 200, saved.text)
                admin = self.login(self.owner)
                self.assertEqual(admin.get("/admin/users?search=secret%20name").json()[0]["display_name"], "Secret Name")
                uid = self.member
                db.execute("SELECT set_config('docgems.account',%s,true)", (str(uid),))
                profile = db.execute("SELECT email,display_name,protected FROM docgems.profiles WHERE id=%s", (uid,)).fetchone()
                self.assertEqual(profile["email"], digest(f"{uid}@example.org"))
                self.assertEqual(profile["display_name"], "-")
                self.assertIsNotNone(profile["protected"])
                row = db.execute("SELECT settings,protected FROM docgems.user_preferences WHERE user_id=%s",
                                 (uid,)).fetchone()
                self.assertEqual(row["settings"], "-")
                self.assertIsNotNone(row["protected"])
                for table, column in [("conversations", "title"), ("turns", "question"), ("sessions", "device")]:
                    rows = db.execute(f"SELECT {column},protected FROM docgems.{table} WHERE user_id=%s", (uid,)).fetchall()
                    self.assertTrue(rows)
                    self.assertTrue(all(row[column] == "-" and row["protected"] for row in rows))
                self.assertEqual(db.execute("SELECT response FROM docgems.turns WHERE user_id=%s", (uid,)).fetchone()["response"], {})
                with patch.dict(os.environ, {"DOCGEMS_DATABASE_KEYS": new + "," + old}, clear=True):
                    convert(db, DatabaseCrypto(), apply=True)
                with self.assertRaises(DocumentKeyError):
                    crypto.check(db)
                with patch.dict(os.environ, {"DOCGEMS_DATABASE_KEYS": new}, clear=True):
                    self.assertEqual(convert(db, DatabaseCrypto(), verify=True)[1], 0)
                self.config["DOCGEMS_DATABASE_KEYS"] = new
                rotated = self.login(self.member)
                self.assertEqual(rotated.get("/v1/preferences", headers=headers).json()["preferences"]
                                 ["instructions"], "Use plain English.")
                self.assertEqual(rotated.get("/v1/chats?q=monday").json()[0]["title"], "Second chat")
                import io
                import json
                import pyzipper
                headers = {**POST, "X-DocGems-Account": str(uid)}
                password = "fixture zip key"
                archive = rotated.post("/v1/privacy/export", headers=headers, json={"password": password})
                self.assertEqual(archive.status_code, 200)
                with pyzipper.AESZipFile(io.BytesIO(archive.content)) as data:
                    data.setpassword(password.encode())
                    payload = json.loads(data.read("account.json"))
                    self.assertEqual(payload["preferences"]["instructions"], "Use plain English.")
                self.assertEqual(payload["profile"]["display_name"], "Secret Name")
                self.assertEqual(payload["turns"][0]["response"]["claims"][0]["text"], "Monday")
                self.assertNotIn("protected", payload["sessions"][0])
                self.assertNotIn("protected", payload["conversations"][0])
                self.config["SUPABASE_SECRET_KEY"] = "sb_secret_fixture"
                user = self.login(uid)
                with patch("rag_training.google_login.httpx.request", return_value=SimpleNamespace(status_code=503)):
                    result = self.post_pending_deletion(user, headers=headers, json={"confirmation": "DELETE ACCOUNT"})
                self.assertEqual(result.json(), {"cleanup_pending": True})
                job = db.execute("SELECT email_digest FROM docgems.account_deletions WHERE user_id=%s", (uid,)).fetchone()
                self.assertEqual(job["email_digest"], digest(f"{uid}@example.org"))

    def test_unverified_chat_can_show_sources(self):
        user = self.login(self.member)
        question = {"action": "ask", "question": "Ge me Policy details from the document", "temporary": True}
        passage = dict(id="S1", file="rules.pdf", start=1, end=2, text="Policy requires approval.")
        with patch("rag_training.api.RAGPipeline.retrieve", return_value=[passage]), patch(
                "rag_training.api.RAGPipeline.answer_passages", return_value=[]):
            response = user.post("/v1/chats/send", headers=POST, json=question)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()["response"]
            self.assertEqual(data["status"], "insufficient_evidence")
            self.assertEqual(data["claims"], [])
            self.assertEqual(data["passages"][0]["text"], passage["text"])
            question["action"] = "retrieve"
            result = user.post("/v1/chats/send", headers=POST, json=question)
            self.assertEqual(result.json()["response"][0]["text"], passage["text"])

    def test_review_survives_saved_chat(self):
        user = self.login(self.member)
        with patch("rag_training.api.RAGPipeline.retrieve", return_value=[]):
            result = user.post("/v1/chats/send", headers=POST, json={"action": "ask", "question": "test"})
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data["response"]["review"], {"reason": "no_passages"})
        turns = user.get("/v1/chats/" + data["chat_id"]).json()["turns"]
        self.assertEqual(turns[0]["response"]["review"], {"reason": "no_passages"})

    def test_signed_in_page_identity(self):
        import json
        from html import unescape
        import re
        user = self.login(self.member)
        page = user.get("/dashboard")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["cache-control"], "no-store")
        identity = json.loads(unescape(re.search(r'data-identity="([^"]+)"', page.text)[1]))
        self.assertEqual(identity.pop("history_enabled"), user.get("/auth/me").json()["history_enabled"])
        self.assertNotIn("email", identity)
        self.assertEqual(identity["id"], str(self.member))
        self.assertEqual(identity["session_id"], user.get("/auth/session").json()["session_id"])

    def test_pool_reuse_and_isolation(self):
        with patch.dict(os.environ, self.config | {"DOCGEMS_DB_POOL_SIZE": "1"}):
            accounts = GoogleLogin().accounts
            accounts.open_pool()
        self.addCleanup(accounts.close_pool)
        with accounts.connection() as db:
            first = db.info.backend_pid
            db.execute("SELECT set_config('docgems.account',%s,true)", (str(self.owner),))
            db.execute("SELECT set_config('docgems.workspace','private',true)")
        with accounts.connection() as db:
            self.assertEqual(db.info.backend_pid, first)
            row = db.execute("SELECT current_setting('docgems.account',true) a, "
                             "current_setting('docgems.workspace',true) w").fetchone()
            self.assertFalse(row["a"])
            self.assertFalse(row["w"])
        with self.assertRaises(ValueError), accounts.connection() as db:
            db.execute("SELECT set_config('docgems.workspace','bad',true)")
            raise ValueError("rollback")
        with accounts.connection() as db:
            self.assertFalse(db.execute("SELECT current_setting('docgems.workspace',true) w").fetchone()["w"])

    def test_workspace_indexes_transactional_rerun(self):
        with self.db.transaction():
            self.db.execute(Path("migrations/013_workspace_performance.sql").read_text())
            rows = self.db.execute("""
                SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
                WHERE i.indrelid='docgems.conversations'::regclass AND i.indisvalid
                  AND c.relname IN ('workspace_chat_pages','workspace_chat_activity')
            """).fetchall()
            self.assertEqual(len(rows), 2)

    def test_paged_history(self):
        user = self.login(self.member)
        with patch("rag_training.api.RAGPipeline.retrieve", return_value=[]):
            for n in range(3):
                result = user.post("/v1/chats/send", headers=POST, json={
                    "action": "retrieve", "question": f"Search {n}", "files": [f"notes{n}.txt"]})
                self.assertEqual(result.status_code, 200)
        page = user.get("/v1/chats?page_size=1&offset=1&context=true&archived=false").json()
        self.assertEqual(page["total"], 3)
        self.assertEqual(page["items"][0]["selected_files"], ["notes1.txt"])
        self.assertEqual(user.get("/v1/chats?page_size=1&q=Search&offset=2").json()["total"], 3)
        self.assertEqual(user.get("/v1/chats?page_size=1&archived=true").json()["total"], 0)
        self.assertEqual(user.get("/v1/chats?page_size=101").status_code, 422)

    def test_document_context(self):
        user = self.login(self.member)
        with patch("rag_training.api.RAGPipeline.retrieve", return_value=[]):
            result = user.post("/v1/chats/send", headers=POST, json={
                "action": "retrieve", "question": "Check this", "files": ["notes.txt"]})
        self.assertEqual(result.status_code, 200, result.text)
        url = "/v1/chats/" + result.json()["chat_id"]
        turn = user.get(url).json()["turns"][0]
        self.assertEqual(turn["selected_files"], ["notes.txt"])
        self.assertEqual(turn["response"], [])
        self.assertEqual(user.get("/v1/chats?context=true&q=notes").json()[0]["selected_files"], ["notes.txt"])
        self.assertEqual(self.login(self.other).get(url).status_code, 404)

    def test_saved_chats(self):
        user = self.login(self.member)
        admin = self.login(self.owner)
        question = {"action": "ask", "question": "When is leave allowed?"}
        answer = [{"text": "Monday", "citations": [
            {"id": "P1", "file": "policy.pdf", "start": 1, "end": 2, "page": 4, "quote": "Monday"}]}]
        with patch("rag_training.api.RAGPipeline.ask", return_value=answer) as ask:
            def send(c, **extra):
                return c.post("/v1/chats/send", headers=POST, json={**question, **extra})

            first = send(user)
            self.assertEqual(first.status_code, 200, first.text)
            chat_id = first.json()["chat_id"]
            path = "/v1/chats/" + chat_id
            # Check database enforcement independently of the API owner filters.
            with psycopg.connect(self.config["DATABASE_URL"]) as restricted:
                restricted.execute("SELECT set_config('docgems.account', %s, true)", (str(self.owner),))
                self.assertIsNone(restricted.execute("SELECT id FROM docgems.conversations WHERE id=%s",
                                                     (chat_id,)).fetchone())
                self.assertIsNone(restricted.execute("SELECT id FROM docgems.turns WHERE conversation_id=%s",
                                                     (chat_id,)).fetchone())
            self.assertEqual(admin.get("/v1/chats").json(), [])
            self.assertEqual(admin.get(path).status_code, 404)
            self.assertEqual(send(admin, chat_id=chat_id).status_code, 404)
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(admin.post(path + "/rename", headers=POST, json={"title": "x"}).status_code, 404)
            self.assertEqual(admin.post(path + "/delete", headers=POST, json={}).status_code, 404)
            self.assertEqual(user.post(path + "/rename", headers=POST, json={"title": "  "}).status_code, 422)
            self.assertEqual(user.post(path + "/rename", headers=POST, json={"title": "Leave"}).status_code, 200)
            second = send(user, question="Second chat").json()["chat_id"]
            self.assertNotEqual(chat_id, second)
            with patch("rag_training.api.RAGPipeline.retrieve", return_value=[]):
                self.assertEqual(send(user, chat_id=chat_id, action="retrieve", question="Next").status_code, 200)
            user = self.login(self.member)
            self.assertEqual([r["title"] for r in user.get("/v1/chats").json()], ["Leave", "Second chat"])
            turns = user.get(path).json()["turns"]
            self.assertEqual([t["question"] for t in turns], [question["question"], "Next"])
            self.assertEqual(turns[0]["response"]["claims"], answer)
            self.assertEqual(turns[0]["response"]["evidence_confidence"], "direct")
            self.assertEqual(turns[1]["response"], [])
            turn_id = first.json()["turn_id"]
            turn_path = f"{path}/turns/{turn_id}"
            for url, payload in [
                (turn_path + "/feedback", {"feedback": 1}),
                (turn_path + "/revision", {"revision": "Personal note"}),
                (path + "/state", {"pinned": True, "archived": True}),
                (path + "/branch", {"turn_id": turn_id}),
            ]:
                self.assertEqual(admin.post(url, headers=POST, json=payload).status_code, 404)
                result = user.post(url, headers=POST, json=payload)
                self.assertEqual(result.status_code, 200, result.text)
            empty = user.post(path + "/branch", headers=POST,
                              json={"turn_id": turn_id, "include": False}).json()
            empty_path = "/v1/chats/" + empty["id"]
            self.assertEqual(user.get(empty_path).json()["turns"], [])
            self.assertEqual(user.post(empty_path + "/delete", headers=POST, json={}).status_code, 200)
            fork = "/v1/chats/" + result.json()["id"]
            copied = user.get(fork).json()["turns"]
            self.assertEqual(len(copied), 1)
            self.assertEqual(copied[0]["revision"], "Personal note")
            self.assertIsNone(copied[0]["feedback"])
            self.assertEqual(user.get(path).json()["turns"][0]["feedback"], 1)
            self.assertEqual(user.post(fork + "/delete", headers=POST, json={}).status_code, 200)
            self.assertEqual(len(user.get("/v1/chats?q=MONDAY").json()), 2)
            matches = user.get("/v1/chats?q=personal").json()
            self.assertEqual([row["id"] for row in matches], [chat_id])
            self.assertTrue(matches[0]["pinned"] and matches[0]["archived"])
            self.assertEqual(admin.get("/v1/chats?q=Monday").json(), [])
            self.assertEqual(user.post(path + "/delete", headers=POST, json={}).status_code, 200)
            self.assertEqual(user.get(path).status_code, 404)
            self.assertEqual(send(user, chat_id=chat_id).status_code, 404)
            self.assertEqual(len(user.get("/v1/chats").json()), 1)
            self.assertIsNone(self.db.execute("SELECT id FROM docgems.turns WHERE conversation_id=%s",
                                             (chat_id,)).fetchone())

    def test_uninvited_and_expired(self):
        uid = uuid4()
        with patch.dict(os.environ, self.config, clear=True):
            accounts = GoogleLogin().accounts
        with self.assertRaises(HTTPException):
            accounts.sign_in(uid, "stranger@example.org", 3600)
        token = accounts.sign_in(self.owner, f"{self.owner}@example.org", -1)
        with self.assertRaises(HTTPException):
            accounts.profile(token)
