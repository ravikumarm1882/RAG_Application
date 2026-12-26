import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training import RAGPipeline
from rag_training.auth import COOKIE, LIFETIME, password_hash

try:
    import httpx
    from fastapi.testclient import TestClient
    from rag_training.api import create_app
except ImportError as exc:
    if exc.name not in ("fastapi", "httpx"):
        raise
    raise unittest.SkipTest("Install api and test extras.") from exc


BODY = {"question": "policy", "mode": "bm25"}
KEY = "T" * 36
LOGIN = dict(username="alex", password="fixture password")


class AccessTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rag = RAGPipeline(self.root / ".index", embedder=lambda _: [1., 0.],
                               embedding_model="test", generator=Mock(return_value={"claims": []}))
        (self.root / "policy.txt").write_text("policy alpha")
        self.rag.index(self.root)

    def build(self, env, **options):
        with (patch.dict(os.environ, env, clear=True), patch("rag_training.api.load_dotenv"),
              patch("rag_training.session_audit.Path", side_effect=lambda _: self.root / "audit.sqlite3"),
              patch("rag_training.api.RAGPipeline", return_value=self.rag)):
            return create_app(**options)

    def test_default_dev_no_key_and_limited(self):
        with TestClient(self.build({}, per_minute=3), client=("127.0.0.1", 3445),
                        base_url="http://localhost:8000") as client:
            self.assertIn('data-mode="development"', client.get("/").text)
            self.assertEqual(client.get("/ready").status_code, 200)
            self.assertEqual(client.post("/v1/retrieve", json=BODY).json()[0]["text"], "policy alpha")
            self.assertEqual(client.post("/v1/ask", json=BODY).status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 429)
            self.assertNotIn("security", client.get("/openapi.json").json()["paths"]["/v1/ask"]["post"])

    def test_dev_rejects_remote_and_cross_origin(self):
        app = self.build({"APP_ENV": "development", "AUTH_ENABLED": "false"})
        with TestClient(app, client=("192.0.2.2", 4455), base_url="http://localhost") as remote:
            self.assertEqual(remote.get("/ready").status_code, 403)
        with TestClient(app, client=("127.0.0.1", 4455), base_url="http://localhost") as local:
            for headers in ({"Host": "example.org"}, {"Origin": "https://example.org"},
                            {"Sec-Fetch-Site": "cross-site"}, {"X-Forwarded-For": "192.0.2.2"}):
                self.assertEqual(local.post("/v1/ask", json=BODY, headers=headers).status_code, 403)
            self.assertEqual(local.post("/v1/ask", content=json.dumps(BODY)).status_code, 415)
            self.rag.generator.assert_not_called()

    def test_existing_key_requires_auth(self):
        with TestClient(self.build({"RAG_API_KEY": KEY})) as c:
            self.assertIn('data-mode="api"', c.get("/").text)
            self.assertEqual(c.get("/ready").status_code, 401)
            self.assertEqual(c.get("/ready", headers={"Authorization": "Bearer " + KEY}).status_code, 200)

    def test_unsafe_configurations_fail_at_startup(self):
        for env in ({"APP_ENV": "prodution"}, {"APP_ENV": "production", "AUTH_ENABLED": "false"},
                    {"APP_ENV": "production", "RAG_API_KEY": KEY}, {"AUTH_ENABLED": "true"},
                    {"AUTH_ENABLED": "false", "RAG_API_KEY": KEY},
                    {"RAG_USERS": "{}", "RAG_API_KEY": KEY}):
            with self.assertRaises(ValueError):
                self.build(env)

    def production(self):
        users = {"alex": {"tenant": "default", "password_hash": password_hash(LOGIN["password"])}}
        return self.build({"APP_ENV": "production", "RAG_API_KEY": KEY, "RAG_USERS": json.dumps(users)})

    def test_workspace_routes(self):
        with TestClient(self.production(), base_url="https://example.org") as client:
            for url in ("/dashboard", "/chat", "/chat/history", "/documents/upload", "/settings"):
                result = client.get(url, follow_redirects=False)
                self.assertEqual(result.status_code, 303)
                self.assertTrue(result.headers["location"].startswith("/login?next="))
            self.assertEqual(client.post("/auth/login", json=LOGIN).status_code, 200)
            chat = client.get("/chat")
            self.assertEqual(chat.status_code, 200)
            self.assertNotIn("<footer", chat.text)
            self.assertNotIn('id="landing"', chat.text)
            self.assertIn('<footer', client.get("/").text)
            self.assertEqual(client.get("/missing", headers={"accept": "text/html"}).status_code, 404)
            client.post("/auth/logout", json={})
            self.assertEqual(client.get("/chat", follow_redirects=False).status_code, 303)

    def test_logout_all_is_per_username_even_on_shared_tenant(self):
        users = {name: {"tenant": "default", "password_hash": password_hash(LOGIN["password"])}
                 for name in ("alex", "sam")}
        app = self.build({"APP_ENV": "production", "RAG_API_KEY": KEY, "RAG_USERS": json.dumps(users)})
        with TestClient(app, base_url="https://example.org") as c:
            tokens = []
            for name in ("alex", "sam", "alex"):
                c.cookies.clear()
                self.assertEqual(c.post("/auth/login", json=dict(LOGIN, username=name)).status_code, 200)
                tokens.append(c.cookies[COOKIE])
            info = c.get("/auth/session").json()
            self.assertEqual(info["display_name"], "alex")
            self.assertGreater(info["expires_in"], 0)
            self.assertNotIn(tokens[-1], str(info))
            self.assertEqual(c.post("/auth/logout-all", json={}).status_code, 409)
            self.assertEqual(c.post("/auth/logout-all", json={}, headers={
                "X-DocGems-Session": info["session_id"]}).status_code, 200)
            for token, status in zip(tokens, (401, 200, 401)):
                self.assertEqual(c.get("/auth/session", headers={"Cookie": f"{COOKIE}={token}"}).status_code, status)

    def test_private_password_history(self):
        from rag_training.session_audit import metadata
        from types import SimpleNamespace
        req = SimpleNamespace(client=SimpleNamespace(host="192.0.2.23"),
                              headers={"user-agent": "Android Mobile Chrome/", "x-forwarded-for": "1.2.3.4"})
        self.assertEqual(metadata(req, "masked")["network"], "192.0.2.0/24")
        with TestClient(self.production(), base_url="https://example.org") as c:
            c.post("/auth/login", json=dict(LOGIN, password="wrong"))
            c.post("/auth/login", json=LOGIN)
            c.post("/auth/logout", json={})
            self.assertEqual(c.get("/auth/history").status_code, 401)
            c.post("/auth/login", json=LOGIN)
            rows = c.get("/auth/history").json()
            self.assertEqual([r["outcome"] for r in rows], ["allowed", "allowed", "allowed", "denied"])
            self.assertEqual(rows[1]["details"]["reason"], "logout")
            self.assertNotIn(LOGIN["password"], str(rows))

    def test_production_login_logout_and_api_access(self):
        app = self.production()
        with TestClient(app) as http:
            self.assertEqual(http.post("/auth/login", json=LOGIN).status_code, 403)
        with TestClient(app, base_url="https://example.org") as c:
            self.assertIn('data-mode="production"', c.get("/").text)
            self.assertEqual(c.post("/v1/retrieve", json=BODY).status_code, 401)
            self.assertEqual(c.post("/auth/login", json=dict(LOGIN, password="wrong")).status_code, 401)
            response = c.post("/auth/login", json=LOGIN)
            self.assertEqual(response.status_code, 200)
            for flag in ("httponly", "secure", "samesite=strict", "max-age=3600"):
                self.assertIn(flag, response.headers["set-cookie"].lower())
            token = c.cookies[COOKIE]
            self.assertIn('data-session="yes"', c.get("/").text)
            self.assertEqual(c.post("/v1/retrieve", json=BODY).status_code, 200)
            self.assertEqual(c.get("/ready", headers={"Authorization": "Bearer invalid"}).status_code, 401)
            self.assertEqual(c.post("/auth/logout", json={}, headers={"Origin": "https://other.org"}).status_code, 403)
            self.assertEqual(c.post("/auth/logout", json={}).status_code, 200)
            self.assertEqual(c.get("/ready", headers={"Cookie": f"{COOKIE}={token}"}).status_code, 401)
            self.assertEqual(c.get("/ready", headers={"Authorization": "Bearer " + KEY}).status_code, 200)

    def test_tenant_sessions_and_expiry(self):
        other = RAGPipeline(self.root / ".other", embedding_model="test", embedder=lambda _: [1., 0.])
        (self.root / "policy.txt").write_text("policy beta")
        other.index(self.root)
        users = {"alex": {"tenant": "beta", "password_hash": password_hash(LOGIN["password"])}}
        env = {"APP_ENV": "production", "RAG_TENANTS": json.dumps({"alpha": KEY, "beta": "B"*32}),
               "RAG_USERS": json.dumps(users)}
        self.rag.index_path = self.root / "alpha"
        other.index_path = self.root / "beta"
        with (patch.dict(os.environ, env, clear=True), patch("rag_training.api.load_dotenv"),
              patch("rag_training.session_audit.Path", side_effect=lambda _: self.root / "audit.sqlite3"),
              patch("rag_training.api.RAGPipeline", side_effect=[self.rag, other])):
            app = create_app()
        with TestClient(app, base_url="https://example.org") as c:
            self.assertEqual(c.post("/auth/login", json=LOGIN).status_code, 200)
            self.assertEqual(c.post("/v1/retrieve", json=BODY).json()[0]["text"], "policy beta")
            auth = {"Authorization": "Bearer " + KEY}
            self.assertEqual(c.post("/v1/retrieve", headers=auth, json=BODY).json()[0]["text"], "policy alpha")
            with patch("rag_training.auth.time") as clock:
                clock.monotonic.return_value = 10**12 + LIFETIME
                self.assertEqual(c.get("/ready").status_code, 401)
