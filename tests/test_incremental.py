import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training.pipeline import RAGPipeline


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.doc = self.root / "policy.md"
        self.doc.write_text("# Hours\nMorning\n# Leave\nAnnual")
        self.embed = Mock(return_value=[1., 0.])
        self.rag = self.pipeline()
        self.assertEqual(self.rag.index(self.root), 2)
        self.assertEqual(self.embed.call_count, 2)
        self.embed.reset_mock()
        self.before = self.rag.store.manifest.read_bytes()

    def pipeline(self, model="fixture", size=128):
        return RAGPipeline(self.root / ".index", embedder=self.embed,
                           embedding_model=model, cache_size=size)

    def test_noop_across_instances_and_force(self):
        rag = self.pipeline()
        with patch("rag_training.store.BATCH_SIZE", 1):
            rag.index(self.root)
        self.embed.assert_not_called()
        self.assertTrue(rag.last_index_stats["unchanged"])
        self.assertEqual(rag.store.manifest.read_bytes(), self.before)
        rag.index(self.root, rebuild=True)
        self.assertEqual(self.embed.call_count, 2)
        self.assertNotEqual(rag.store.manifest.read_bytes(), self.before)

    def test_edit_add_delete_and_metadata_refresh(self):
        self.doc.write_text("# Hours\nEvening\nNight\n# Leave\nAnnual")
        extra = self.root / "extra.txt"
        extra.write_text("Retirement")
        self.rag.index(self.root)
        self.assertEqual(self.rag.last_index_stats, dict(embedded=2, reused=1, unchanged=False))
        self.assertEqual(self.rag.retrieve("Annual", mode="bm25")[0]["start"], 4)
        self.assertFalse(self.rag.retrieve("Morning", mode="bm25"))
        self.assertTrue(self.rag.retrieve("Retirement", mode="bm25"))
        extra.unlink()
        self.embed.reset_mock()
        self.rag.index(self.root)
        self.embed.assert_not_called()
        self.assertFalse(self.rag.retrieve("Retirement", mode="bm25"))

    def test_model_and_title_invalidate_reuse(self):
        self.doc.write_text("# Policies\n## Hours\nMorning\n## Leave\nAnnual")
        self.rag.index(self.root)
        self.assertEqual(self.embed.call_count, 2)
        self.pipeline("other").index(self.root)
        self.assertEqual(self.embed.call_count, 4)

    def test_failed_write_and_empty_source_preserve_active_index(self):
        self.doc.write_text("Replacement")
        with patch.object(self.rag.store, "_write_database", side_effect=OSError):
            with self.assertRaises(OSError):
                self.rag.index(self.root)
        self.doc.unlink()
        with self.assertRaisesRegex(RuntimeError, "No readable"):
            self.rag.index(self.root)
        self.assertEqual(self.before, self.rag.store.manifest.read_bytes())
        self.assertTrue(self.rag.retrieve("Morning", mode="bm25"))

    def test_concurrent_replacement_wins(self):
        generation, _ = self.rag.store.snapshot()
        self.doc.write_text("Updated")
        self.pipeline().index(self.root)
        with self.assertRaisesRegex(RuntimeError, "changed during indexing"):
            self.rag.store.replace([], expected_generation=generation, unchanged=True)

    def test_cache_hits_isolation_and_external_invalidation(self):
        results = self.rag.retrieve("Annual", mode="dense")
        results[0]["text"] = "mutated"
        with patch("rag_training.store.QdrantClient", side_effect=AssertionError):
            self.assertNotEqual(self.rag.retrieve("Annual", mode="dense")[0]["text"], "mutated")
        self.rag.retrieve("Annual", mode="hybrid")
        self.embed.assert_called_once()
        self.doc.write_text("Replacement")
        self.pipeline().index(self.root)
        self.assertEqual(self.rag.retrieve("Annual", mode="dense")[0]["text"], "Replacement")
        self.assertEqual(self.embed.call_count, 3)

    def test_eviction_disabled_and_transient_failure(self):
        rag = self.pipeline(size=1)
        for question in ["A", "B", "A"]:
            rag.retrieve(question)
        self.assertEqual(self.embed.call_count, 3)
        rag = self.pipeline(size=0)
        rag.retrieve("A")
        rag.retrieve("A")
        self.assertEqual(self.embed.call_count, 5)
        self.embed.side_effect = [TimeoutError, [1., 0.]]
        with self.assertLogs("rag_training.store", level="WARNING"):
            self.assertFalse(self.rag.retrieve("absent"))
        self.assertTrue(self.rag.retrieve("absent"))
