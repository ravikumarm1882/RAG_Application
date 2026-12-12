import os
import unittest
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
    def test_pkce_and_callback(self):
        with client(ENV) as c:
            self.assertIn('data-mode="supabase"', c.get("/").text)
            result = c.get("/auth/google")
            self.assertIn("code_challenge_method=s256", result.headers["location"].lower())
            self.assertIn("provider=google", result.headers["location"])
            verifier = c.cookies[FLOW]
            with patch.object(GoogleLogin, "exchange", return_value=("opaque", 600)) as exchange:
                response = c.get("/auth/callback?code=sample")
                exchange.assert_called_once_with("sample", verifier)
                self.assertEqual(response.headers["location"], "/")
                self.assertEqual(c.cookies[COOKIE], "opaque")
                self.assertIn("HttpOnly", response.headers["set-cookie"])
                self.assertNotIn(FLOW, c.cookies)
                self.assertEqual(c.get("/auth/callback?code=sample").headers["location"], "/?signin=failed")
                self.assertEqual(exchange.call_count, 1)
            self.assertEqual(c.post("/auth/me", json={}).status_code, 403)
            self.assertEqual(c.get("/v1/documents").status_code, 404)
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


@unittest.skipUnless(DSN, "Use a disposable PostgreSQL database for account integration tests.")
class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.owner, self.member, self.other = uuid4(), uuid4(), uuid4()
        self.db = psycopg.connect(DSN, autocommit=True)
        self.addCleanup(self.db.close)
        self.db.execute(Path("migrations/001_accounts.sql").read_text())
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

            def personal(path):
                return RAGPipeline(root / path.name / ".index", embedding_model="test")

            user = self.login(self.member)
            with patch("rag_training.api.RAGPipeline", side_effect=personal):
                for c, word in [(user, "Clover"), (self.login(self.owner), "Orchid")]:
                    result = c.post("/v1/retrieve", headers=POST, json={"question": "policy", "mode": "bm25"})
                    self.assertEqual([p["text"] for p in result.json()], ["Policy " + word])
            for _ in range(3):
                self.login(self.member)
            self.assertEqual(user.get("/auth/me").status_code, 401)

    def test_uninvited_and_expired(self):
        uid = uuid4()
        with patch.dict(os.environ, self.config, clear=True):
            accounts = GoogleLogin().accounts
        with self.assertRaises(HTTPException):
            accounts.sign_in(uid, "stranger@example.org", 3600)
        token = accounts.sign_in(self.owner, f"{self.owner}@example.org", -1)
        with self.assertRaises(HTTPException):
            accounts.profile(token)
