import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from rag_training.pipeline import RAGPipeline
from rag_training.ranking import cached_scores


class RankingTests(unittest.TestCase):
    def test_score_cache_tracks_order_and_evicts(self):
        scorer = Mock(return_value=[.1, .9])
        score = cached_scores(scorer, 1)
        for texts in (["a", "b"], ["a", "b"], ["b", "a"], ["a", "b"]):
            self.assertEqual(score("q", texts), (.1, .9))
        self.assertEqual(scorer.call_count, 3)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.scorer = Mock(return_value=[.8, .9, .7])
        self.rag = RAGPipeline(temp.name, top_k=2, embedding_model="fixture",
                               embedder=Mock(return_value=[1., 0.]), generator=Mock(),
                               reranker=self.scorer, mmr_lambda=.7)
        self.rag.store.replace([
            dict(file=name, text=text, start=1, end=1, vector=vector)
            for name, text, vector in [
                ("a", "bill bill bill", [1., 0.]),
                ("b", "bill bill date", [.99, .1]),
                ("c", "bill support hours", [0., 1.]),
            ]
        ])

    def test_diverse_context_and_citations(self):
        self.rag.generator.return_value = {"claims": [
            dict(text="Support", evidence=[dict(id="S2", quote="support hours")])
        ]}
        claim, = self.rag.ask("bill", mode="bm25")
        self.rag.embedder.assert_not_called()
        self.assertEqual(claim["citations"][0]["file"], "c")
        passages = self.rag.generator.call_args.args[1]
        self.assertEqual([p["file"] for p in passages], ["b", "c"])
        self.assertTrue(all("vector" not in p for p in passages))
        self.assertEqual(len(self.scorer.call_args.args[1]), 3)

    def test_rerank_and_relevance_only_mmr_agree(self):
        for weight in (None, 1.):
            self.rag.mmr_lambda = weight
            result = self.rag.retrieve("bill", mode="bm25")
            self.assertEqual([p["file"] for p in result], ["b", "a"])

    def test_mmr_without_scorer(self):
        self.rag.reranker = None
        self.rag.mmr_lambda = 0.
        result = self.rag.retrieve("bill", mode="hybrid")
        self.assertEqual([p["file"] for p in result], ["a", "c"])

    def test_failure_policy(self):
        self.rag.mmr_lambda = None
        self.scorer.side_effect = RuntimeError("unavailable")
        with self.assertLogs("rag_training.ranking", level="WARNING"):
            result = self.rag.retrieve("bill", mode="bm25")
        self.assertEqual([p["file"] for p in result], ["a", "b"])
        self.rag.strict_rerank = True
        with self.assertRaisesRegex(RuntimeError, "Reranking failed"):
            self.rag.retrieve("bill", mode="bm25")

    def test_empty_single_and_invalid_scores(self):
        self.assertFalse(self.rag.retrieve("absent", mode="bm25"))
        self.assertEqual(len(self.rag.retrieve("date", mode="bm25")), 1)
        self.scorer.assert_not_called()
        self.rag.strict_rerank = True
        for scores in ([.9], [.1, float("nan"), .2]):
            self.scorer.return_value = scores
            with self.assertRaisesRegex(RuntimeError, "Reranking failed"):
                self.rag.retrieve("bill", mode="bm25")

    def test_invalid_settings(self):
        for options in (dict(mmr_lambda=-.1), dict(mmr_lambda=1.1), dict(candidate_k=0)):
            with self.assertRaises(ValueError):
                RAGPipeline(**options)
