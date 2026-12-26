import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rag_training import RAGPipeline, providers
from rag_training.runtime import measure
from rag_training.local_ai import BGE, E5, LocalEmbedder, ollama_json, privacy_mode


class PrivateModeTests(unittest.TestCase):
    @patch.dict(os.environ, PRIVACY_MODE="private", DOCGEMS_EXTRACTIVE="1")
    @patch("rag_training.providers.ollama_json")
    def test_extract_only_existing_line(self, generate):
        passages = [{"id": "S2", "text": "Heading\n\nExact source."}]
        generate.return_value = {"line": 2}
        claim, = providers.groq_generate("question", passages)["claims"]
        self.assertEqual(claim["evidence"], [{"id": "S2", "quote": "Exact source."}])
        for invalid in (0, -1, 3, True, "2"):
            generate.return_value = {"line": invalid}
            self.assertEqual(providers.groq_generate("question", passages)["claims"], [])

    @patch("rag_training.local_ai.HTTPConnection")
    def test_interrupted_stream(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.readline.side_effect = [b'{"message":{"content":"{}"}}', b""]
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            ollama_json("test", "private", {})
        connection.return_value.close.assert_called_once()

    @patch.dict(os.environ, PRIVACY_MODE="private", DOCGEMS_EXTRACTIVE="1")
    @patch("rag_training.providers.ollama_json")
    def test_comparison_requires_multiple_lines(self, generate):
        passages = [{"id": "S1", "text": "First"}, {"id": "S2", "text": "Second"}]
        generate.return_value = {"first": 1, "second": 1}
        self.assertEqual(providers.groq_generate("Compare", passages)["claims"], [])
        generate.return_value = {"first": 1, "second": 2}
        claims = providers.groq_generate("Compare", passages)["claims"]
        self.assertEqual([c["text"] for c in claims], ["First", "Second"])

    def setUp(self):
        from rag_training.model_management import _active_embedding
        _active_embedding.cache_clear()
        self.addCleanup(_active_embedding.cache_clear)
        self.enterContext(patch("rag_training.model_management.POLICY",
                                Path(self.enterContext(TemporaryDirectory())) / "policy.json"))
        env = patch.dict(os.environ, {"GROQ_API_KEY": "unused", "GEMINI_API_KEY": "unused"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_opt_in_and_index_isolation(self):
        self.assertEqual(privacy_mode(), "private")
        private = RAGPipeline()
        self.assertIsInstance(private.embedder, LocalEmbedder)
        self.assertEqual(private.embedder.name, BGE)
        with patch.dict(os.environ, LOCAL_EMBEDDING_MODEL=E5):
            self.assertNotEqual(private.index_path, RAGPipeline().index_path)
        for value in ("other", "hybrid", "cloud"):
            with patch.dict(os.environ, PRIVACY_MODE=value):
                with self.assertRaises(ValueError):
                    RAGPipeline()
        with patch.dict(os.environ, PRIVACY_MODE="hybrid", ALLOW_EXTERNAL_AI="true"):
            self.assertEqual(private.index_path, RAGPipeline().index_path)
            with self.assertRaises(RuntimeError):
                providers.gemini_embed("private")
        with patch.dict(os.environ, PRIVACY_MODE="cloud", ALLOW_EXTERNAL_AI="true"):
            self.assertIs(RAGPipeline().embedder, providers.gemini_embed)
            self.assertNotEqual(private.index_path, RAGPipeline().index_path)

    @patch("rag_training.providers.provider_request", side_effect=AssertionError("cloud request"))
    def test_running_private_pipeline_rejects_policy_change(self, cloud):
        rag = RAGPipeline()
        passage = {"id": "S1", "text": "test", "file": "a", "start": 1, "end": 1}
        with patch.dict(os.environ, PRIVACY_MODE="cloud", ALLOW_EXTERNAL_AI="true"):
            with self.assertRaisesRegex(RuntimeError, "policy changed"):
                rag.answer_passages("question", [passage])
        cloud.assert_not_called()

    @patch("rag_training.providers.provider_request", side_effect=AssertionError("cloud request"))
    @patch("rag_training.providers.ollama_json")
    def test_all_structured_paths_are_local(self, local, cloud):
        local.side_effect = [{"claims": []}, {}, {"queries": []}, {}, {"verdicts": []}]
        providers.groq_generate("question", [])
        providers.groq_assess("question", [])
        providers.groq_rewrite("question")
        providers.groq_plan("question", [], False)
        providers.groq_verify([], [])
        self.assertEqual(local.call_count, 5)
        with self.assertRaises(RuntimeError):
            providers.gemini_embed("private")
        cloud.assert_not_called()

    @patch("rag_training.local_ai.HTTPConnection")
    def test_loopback_and_schema(self, connection):
        for url in ("https://example.org", "http://localhost:80@external", "http://127.0.0.1:0"):
            with patch.dict(os.environ, OLLAMA_BASE_URL=url), self.assertRaises(ValueError):
                ollama_json("test", "private", {})
        with patch.dict(os.environ, OLLAMA_MODEL="model:cloud"), self.assertRaises(ValueError):
            ollama_json("test", "private", {})
        connection.assert_not_called()
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"message": {"content": '{"claims":[]}'},
                                                 "prompt_eval_count": 23, "eval_count": 7})
        response.readline.side_effect = [
            b'{"message":{"content":"{\\"claims\\":"},"done":false}',
            b'{"message":{"content":"[]}"},"done":true,"prompt_eval_count":23,"eval_count":7}',
        ]
        with measure() as stats:
            self.assertEqual(providers.groq_generate("question", []), {"claims": []})
        self.assertIn("ttft_ms", stats)
        self.assertEqual(stats["ollama_tokens"], 30)
        args = connection.return_value.request.call_args.args
        self.assertEqual(args[1], "/api/chat")
        self.assertEqual(json.loads(args[2])["format"], providers.CLAIMS_SCHEMA)
        with patch.dict(os.environ, OLLAMA_VISION_MODEL="local-vision"):
            ollama_json("Describe", "Chart", {}, image="fixture")
        payload = json.loads(connection.return_value.request.call_args.args[2])
        self.assertEqual(payload["model"], "local-vision")
        self.assertEqual(payload["messages"][1]["images"], ["fixture"])
        self.assertNotIn("think", payload)
        with patch.dict(os.environ, OLLAMA_VISION_MODEL="qwen3-vl:2b"):
            ollama_json("Describe", "Chart", {}, image="fixture")
        self.assertIs(json.loads(connection.return_value.request.call_args.args[2])["think"], False)

    @patch("rag_training.providers.provider_request", side_effect=AssertionError("cloud fallback"))
    @patch("rag_training.local_ai.HTTPConnection")
    def test_no_redirect_or_fallback(self, connection, cloud):
        response = connection.return_value.getresponse.return_value
        response.status = 307
        with self.assertRaises(RuntimeError):
            providers.groq_generate("question", [])
        connection.return_value.request.side_effect = ConnectionRefusedError
        with self.assertRaises(RuntimeError):
            providers.groq_generate("question", [])
        cloud.assert_not_called()

    @patch("rag_training.providers.provider_request")
    def test_remote_modes_require_opt_in_and_select_the_expected_providers(self, request):
        request.return_value = {"choices": [{"message": {"content": '{"claims":[]}'}}]}
        with patch.dict(os.environ, PRIVACY_MODE="hybrid", ALLOW_EXTERNAL_AI="true"):
            self.assertIsInstance(RAGPipeline().embedder, LocalEmbedder)
            providers.groq_generate("example", [])
            self.assertEqual(request.call_args.args[0], "Groq")
        with patch.dict(os.environ, PRIVACY_MODE="cloud", ALLOW_EXTERNAL_AI="true"):
            request.return_value = {"embedding": {"values": [1.] * providers.DIMENSIONS}}
            RAGPipeline().embedder("example")
            self.assertEqual(request.call_args.args[0], "Gemini")

    def test_bad_config_fails_closed(self):
        with patch.dict(os.environ, ALLOW_CLOUD_FALLBACK="true"):
            with self.assertRaises(ValueError):
                RAGPipeline()
        with patch.dict(os.environ, LOCAL_EMBEDDING_MODEL="missing"):
            with self.assertRaises(ValueError):
                RAGPipeline()
