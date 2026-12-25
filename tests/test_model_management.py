"""Private AI inventory and policy tests. No live provider calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

from fastapi import HTTPException

from rag_training import local_ai, model_management as models


class ModelTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(models._active_embedding.cache_clear)
        models._active_embedding.cache_clear()
        for context in (patch.object(models, "POLICY", Path(tmp.name) / "policy.json"),
                        patch.dict(os.environ, PRIVACY_MODE="private", LOCAL_EMBEDDING_MODEL=local_ai.BGE,
                                   OLLAMA_MODEL="old", OLLAMA_BASE_URL="http://localhost:11434")):
            context.start()
            self.addCleanup(context.stop)
        self.change = models.Policy(approved={"local:1": "original"}, generation="local:1",
                                    vision="", embedding=local_ai.BGE, revision=0)

    def test_inventory_rejects_remote_models_and_invalid_urls(self):
        rows = [{"name": name, "digest": "x"} for name in ("local:1", "remote:cloud", "../other")]
        rows.append({"name": "alias", "remote_host": "remote", "digest": "y"})
        with patch.object(models, "call", return_value={"models": rows}):
            self.assertEqual(list(models.tags()), ["local:1"])
        with patch.dict(os.environ, OLLAMA_BASE_URL="http://example.org:11434"):
            with self.assertRaises(ValueError):
                models.tags()
            self.assertIn("loopback", models.inventory()["error"])

    def test_policy_persists_and_changed_digest_blocks_inference(self):
        with patch.object(models, "tags", return_value={"local:1": {"digest": "original"}}) as tags, \
                patch.object(models, "capabilities", return_value=["completion"]):
            self.assertEqual(models.inference_model(), "old")
            models.save(self.change)
            self.assertEqual(models.inference_model(), "local:1")
            with self.assertRaises(RuntimeError):
                models.inference_model(True)
            tags.return_value["local:1"]["digest"] = "replacement"
            with self.assertRaises(RuntimeError):
                local_ai.ollama_json("test", "private", {})
            models.POLICY.write_text("invalid")
            with self.assertRaises(RuntimeError):
                models.inference_model()

    def test_invalid_defaults_and_vision_are_rejected(self):
        with patch.object(models, "tags", return_value={"local:1": {"digest": "original"}}), \
                patch.object(models, "capabilities", return_value=["completion"]):
            for change in ({"generation": "other"}, {"vision": "local:1"}, {"embedding": "unknown"},
                           {"approved": {"local:1": "other"}}):
                with self.assertRaises(HTTPException):
                    models.save(self.change.model_copy(update=change))
            self.assertFalse(models.POLICY.exists())

    def test_embedding_switch_waits_for_restart(self):
        self.change.approved = {}
        self.change.generation = ""
        self.change.embedding = local_ai.E5
        with patch.object(models, "installed", return_value=True), patch.object(local_ai, "_load"):
            models.save(self.change)
        self.assertEqual(local_ai.LocalEmbedder().name, local_ai.BGE)
        models._active_embedding.cache_clear()
        self.assertEqual(local_ai.LocalEmbedder().name, local_ai.E5)
        with self.assertRaises(RuntimeError):
            models.inference_model()
