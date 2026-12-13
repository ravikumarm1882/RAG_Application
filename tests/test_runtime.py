import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from rag_training.pipeline import RAGPipeline
from rag_training.providers import provider_request
from rag_training.runtime import Circuit, cancellation_scope, check_time


def request(provider="Gemini"):
    return provider_request(provider, "https://example.invalid", {}, {})


def error(code, headers=None):
    return HTTPError("https://example.invalid", code, "private", headers or {}, io.BytesIO())


class RuntimeTests(unittest.TestCase):
    def test_stop_is_scoped_to_one_query(self):
        with cancellation_scope() as flag:
            check_time()
            flag.set()
            with self.assertRaisesRegex(TimeoutError, "stopped"):
                check_time()
        check_time()

    def test_single_probe_and_late_success(self):
        breaker = Circuit()
        old = breaker.enter()
        for _ in range(3):
            breaker.finish(breaker.enter(), True)
        breaker.finish(old, False)
        self.assertIsNone(breaker.enter())
        with patch("rag_training.runtime.time.monotonic", return_value=breaker.until + 1):
            probe = breaker.enter()
            self.assertIsNotNone(probe)
            self.assertIsNone(breaker.enter())
            breaker.finish(probe, False)
        self.assertEqual(breaker.failures, 0)

    @patch("rag_training.providers.time.sleep")
    @patch("rag_training.providers.urlopen")
    def test_retry_after_and_exponential_backoff(self, send, sleep):
        send.side_effect = [error(429, {"Retry-After": "1"}), error(503), io.BytesIO(b"{}")]
        with patch("rag_training.providers.random.uniform", return_value=.3):
            self.assertEqual(request(), {})
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1., .6])
        self.assertEqual(send.call_count, 3)

    @patch("rag_training.providers.time.sleep")
    @patch("rag_training.providers.urlopen")
    def test_nonretryable_and_over_budget(self, send, sleep):
        send.side_effect = [error(401), error(429, {"Retry-After": "120"}), TimeoutError()]
        for provider in ("Gemini", "Gemini", "Groq"):
            with self.assertRaises(RuntimeError):
                request(provider)
        sleep.assert_not_called()
        self.assertEqual(send.call_count, 3)

    @patch("rag_training.providers.time.sleep")
    @patch("rag_training.providers.urlopen")
    def test_exhaustion_open_and_recovery(self, send, sleep):
        rag = RAGPipeline(generator=lambda *_: request())
        rag.retrieve = Mock(return_value=[{"id": "S1"}])
        send.side_effect = TimeoutError()
        for _ in range(3):
            with self.assertRaisesRegex(RuntimeError, "request failed"):
                rag.ask("q")
        with self.assertRaisesRegex(RuntimeError, "cooldown"):
            rag.ask("q")
        self.assertEqual(send.call_count, 9)
        self.assertEqual(sleep.call_count, 6)
        self.assertEqual(rag.runtime.circuits["Groq"].failures, 0)
        send.side_effect = [io.BytesIO(b"{}")]
        with patch("rag_training.runtime.time.monotonic", return_value=rag.runtime.circuits["Gemini"].until + 1):
            self.assertEqual(rag.ask("q"), [])
        self.assertEqual(rag.runtime.circuits["Gemini"].failures, 0)

    def test_deadline_prevents_generation(self):
        rag = RAGPipeline(deadline=1, generator=Mock())
        with patch("rag_training.runtime.time.monotonic", return_value=0) as clock:
            def slow(*args, **kwargs):
                clock.return_value = 2
                return [{"id": "S1"}]
            rag.retrieve = slow
            with self.assertRaisesRegex(TimeoutError, "deadline"):
                rag.ask("q")
        rag.generator.assert_not_called()
        with self.assertRaises(ValueError):
            RAGPipeline(deadline=float("nan"))

    def test_trace_privacy_cache_and_fallback(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "private.md").write_text("private passage")
            embed = Mock(return_value=[1., 0.])
            rag = RAGPipeline(root / ".index", trace=True, embedder=embed,
                              embedding_model="fixture", generator=lambda *_: {"claims": []})
            with patch("sys.stderr", new_callable=io.StringIO) as stream:
                rag.index(root)
                embed.side_effect = RuntimeError("private key")
                rag.ask("private question")
                rag.retrieve("private", mode="bm25")
                rag.retrieve("private", mode="bm25")
            raw = stream.getvalue()
            self.assertNotIn("private", raw)
            rows = [json.loads(line) for line in raw.splitlines() if line.startswith("{")]
            self.assertEqual(len({r["trace_id"] for r in rows}), 4)
            events = {r["event"]: r for r in rows}
            self.assertEqual(events["fallback"]["trace_id"], events["ask"]["trace_id"])
            self.assertEqual(events["cache_hit"]["cache"], "candidates")
            self.assertEqual(events["ask"]["status"], "ok")

    def test_index_can_change_during_embedding(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            doc = root / "a.txt"
            doc.write_text("before")
            writer = RAGPipeline(root / ".index", embedder=lambda _: [1., 0.], embedding_model="test")
            writer.index(root)
            def embed(_):
                doc.write_text("after")
                writer.index(root)
                return [1., 0.]
            reader = RAGPipeline(root / ".index", embedder=embed, embedding_model="test")
            self.assertEqual(reader.retrieve("query", mode="dense")[0]["text"], "after")
