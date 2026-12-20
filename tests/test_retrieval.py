import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training.pipeline import RAGPipeline


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "a.txt").write_text("alpha beta")
        (root / "b.txt").write_text("beta beta")
        self.embed = Mock(side_effect=[[1., 0.], [0., 1.], [1., 0.]])
        self.rag = RAGPipeline(root / ".index", top_k=1, embedder=self.embed,
                               embedding_model="test", generator=Mock())
        self.rag.index(root)

    def test_benchmark_modes(self):
        self.embed.side_effect = TimeoutError
        self.assertEqual(self.rag.retrieve("beta", mode="bm25")[0]["file"], "b.txt")
        self.assertEqual(self.embed.call_count, 2)
        with self.assertRaises(TimeoutError):
            self.rag.retrieve("beta", mode="dense")

    def test_tied_scores_prefer_dense(self):
        # Dense ranks A before B, while BM25 ranks B before A.
        self.assertEqual(self.rag.retrieve("beta", mode="hybrid")[0]["file"], "a.txt")

    def test_vector_first(self):
        self.assertEqual(self.rag.retrieve("beta")[0]["file"], "a.txt")

    def test_embedding_outage(self):
        self.embed.side_effect = TimeoutError
        with patch("rag_training.store.BATCH_SIZE", 1):
            passage, = self.rag.retrieve("BETA?")
            expected = dict(id="S1", file="b.txt", start=1, end=1, text="beta beta")
            self.assertEqual({key: passage[key] for key in expected}, expected)
        self.assertEqual(self.rag.ask("gamma"), [])
        self.rag.generator.assert_not_called()

    def test_empty_vector_results(self):
        with patch("rag_training.store.SearchIndex.dense", return_value=[]):
            self.assertEqual(self.rag.retrieve("beta")[0]["file"], "b.txt")
        self.rag.store.cache_size = 0
        with patch("rag_training.store.QdrantClient.query_points") as query:
            query.return_value.points = []
            self.assertEqual(self.rag.retrieve("beta")[0]["file"], "b.txt")
            query.assert_called_once()

    def test_dimension_mismatch(self):
        self.embed.side_effect = [[1.]]
        with self.assertRaisesRegex(RuntimeError, "dimensions"):
            self.rag.retrieve("beta")
