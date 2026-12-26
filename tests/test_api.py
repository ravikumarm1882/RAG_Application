import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from rag_training import RAGPipeline

try:
    import httpx
    from fastapi.testclient import TestClient
    from rag_training.api import create_app
except ImportError as exc:
    if exc.name not in ("fastapi", "httpx"):
        raise
    raise unittest.SkipTest("Install the api and test extras.") from exc


KEY_A, KEY_B = "a" * 32, "b" * 32
BODY = {"question": "policy", "mode": "bm25"}


def headers(key=KEY_A):
    return {"Authorization": f"Bearer {key}"}


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pipelines = {}
        for key, tenant in [(KEY_A, "alpha"), (KEY_B, "bravo")]:
            path = Path(tmp.name) / tenant
            path.mkdir()
            (path / "policy.txt").write_text(f"{tenant} policy")
            rag = RAGPipeline(path / ".index", embedder=lambda _: [1., 0.],
                              embedding_model="fixture", generator=Mock(return_value={"claims": []}))
            rag.index(path)
            self.pipelines[key] = rag
        self.rag = self.pipelines[KEY_A]
        self.client = TestClient(create_app(self.pipelines))

    def test_public_homepage_is_separate_from_tenant_data(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        self.assertIn("Upload your files.", page.text)
        self.assertIn('href="/docs"', page.text)
        for secret in (KEY_A, KEY_B, "alpha policy", "bravo policy"):
            self.assertNotIn(secret, page.text)
        self.assertNotIn("/", self.client.get("/openapi.json").json()["paths"])
        self.assertEqual(self.client.post("/v1/retrieve", json=BODY).status_code, 401)

    def test_auth_docs_and_health(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/ready").status_code, 401)
        self.assertEqual(self.client.get("/ready", headers=headers()).status_code, 200)
        schema = self.client.get("/openapi.json").json()
        for route in ("/v1/retrieve", "/v1/ask"):
            self.assertTrue(schema["paths"][route]["post"]["security"])
            self.assertEqual(self.client.post(route, json=BODY, headers=headers("bad")).status_code, 401)
        self.assertNotIn(KEY_A, json.dumps(schema))

    def test_tenant_cache_isolation(self):
        for key, name in [(KEY_A, "alpha"), (KEY_B, "bravo"), (KEY_A, "alpha")]:
            result = self.client.post("/v1/retrieve", headers=headers(key), json=BODY)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()[0]["text"], name + " policy")
            self.assertNotIn("chunk_id", result.json()[0])
            self.assertEqual(result.headers["cache-control"], "no-store")

    def test_validation_and_request_limits(self):
        for body in (dict(BODY, tenant="bravo"), dict(BODY, mode="invalid"),
                     dict(BODY, question="  "), dict(BODY, question="x" * 2001)):
            result = self.client.post("/v1/ask", headers=headers(), json=body)
            self.assertEqual(result.status_code, 422)
            self.assertNotIn("bravo", result.text)
        result = self.client.post("/v1/ask", headers=headers(), json={"question": "x" * 33000})
        self.assertEqual(result.status_code, 413)
        self.rag.generator.assert_not_called()

    def test_answers_and_abstention(self):
        def ask():
            return self.client.post("/v1/ask", headers=headers(), json=BODY).json()
        self.assertEqual(ask(), {"status": "insufficient_evidence", "claims": []})
        self.rag.generator.return_value = {"claims": [
            dict(text="alpha", evidence=[dict(id="S1", quote="alpha")])
        ]}
        answer = ask()
        self.assertEqual(answer["status"], "answered")
        self.assertEqual(answer["evidence_confidence"], "direct")
        self.assertEqual(answer["claims"][0]["citations"][0]["file"], "policy.txt")

    def test_answer_modes_are_validated_and_do_not_persist(self):
        for mode in ("quick", "deep", "balanced"):
            response = self.client.post("/v1/ask", headers=headers(), json=dict(BODY, answer_mode=mode))
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIsNone(self.rag.answer_mode)
        for route, value in (("/v1/ask", "invalid"), ("/v1/retrieve", "deep")):
            response = self.client.post(route, headers=headers(), json=dict(BODY, answer_mode=value))
            self.assertEqual(response.status_code, 422)

    def test_independent_rate_limits(self):
        with TestClient(create_app(self.pipelines, per_minute=1)) as client:
            self.assertEqual(client.get("/ready", headers=headers()).status_code, 200)
            denied = client.get("/ready", headers=headers())
            self.assertEqual(denied.status_code, 429)
            self.assertGreater(int(denied.headers["Retry-After"]), 0)
            self.assertEqual(client.get("/ready", headers=headers(KEY_B)).status_code, 200)

    def test_busy_and_recovery(self):
        started, release = Event(), Event()
        def slow(*args, **kwargs):
            started.set()
            release.wait(5)
            return []
        self.rag.ask = slow
        with TestClient(create_app(self.pipelines, max_concurrent=1)) as client:
            with ThreadPoolExecutor(max_workers=1) as worker:
                pending = worker.submit(client.post, "/v1/ask", headers=headers(), json=BODY)
                try:
                    self.assertTrue(started.wait(3))
                    self.assertEqual(client.get("/health").status_code, 200)
                    self.assertEqual(client.get("/ready", headers=headers()).status_code, 503)
                finally:
                    release.set()
                self.assertEqual(pending.result().status_code, 200)
                self.assertEqual(client.get("/ready", headers=headers()).status_code, 200)

    def test_burst_preserves_tenant_isolation(self):
        with TestClient(create_app(self.pipelines)) as client:
            def request(i):
                if i % 10 == 0:
                    self.assertEqual(client.get("/health").status_code, 200)
                    return
                key, name = (KEY_A, "alpha") if i % 2 else (KEY_B, "bravo")
                result = client.post("/v1/retrieve", headers=headers(key), json=BODY)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()[0]["text"], name + " policy")

            with ThreadPoolExecutor(max_workers=12) as workers:
                list(workers.map(request, range(100)))

    def test_inference_busy(self):
        from rag_training.local_ai import InferenceBusy
        self.rag.ask = Mock(side_effect=InferenceBusy("sensitive"))
        result = self.client.post("/v1/ask", headers=headers(), json=BODY)
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.headers["Retry-After"], "1")
        self.assertNotIn("sensitive", result.text)

    def test_redacted_failures(self):
        for exc, code in [(TimeoutError, 504), (RuntimeError, 503)]:
            self.rag.ask = Mock(side_effect=exc("sensitive"))
            result = self.client.post("/v1/ask", headers=headers(), json=BODY)
            self.assertEqual(result.status_code, code)
            self.assertNotIn("sensitive", result.text)

    @patch("rag_training.api.load_dotenv")
    def test_configuration_fails_closed(self, _):
        for config in ({"APP_ENV": "production"}, {"APP_ENV": "api"}, {"RAG_API_KEY": "short"},
                       {"RAG_TENANTS": json.dumps({"../bad": KEY_A})},
                       {"RAG_TENANTS": json.dumps({"a": KEY_A, "b": KEY_A})}):
            with patch.dict(os.environ, config, clear=True), self.assertRaises(ValueError):
                create_app()
        with self.assertRaises(ValueError):
            create_app({KEY_A: self.rag, KEY_B: self.rag})
