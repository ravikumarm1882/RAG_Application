import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from rag_training.adaptive import candidate_depth, prioritize
from rag_training.answer_modes import configure
from rag_training.pipeline import RAGPipeline
from rag_training.runtime import measure


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(file=f"{i}.txt", text="PX 410 shipment", start=1, end=1)
                     for i in range(9)]
        self.rows[7]["text"] = "Shipment PX-410"
        self.query = "Shipment PX-410"

    def pipeline(self, *, mock_search=True):
        root = self.enterContext(TemporaryDirectory())
        p = RAGPipeline(Path(root)/"index", embedder=lambda _: [1., 0.],
                        embedding_model="fixture", strategy="auto", top_k=2)
        if mock_search:
            p.store.search = Mock(side_effect=lambda embed, depth, **kw: self.rows[:depth])
        return p

    def test_identifier_and_cache_order(self):
        p = self.pipeline()
        with measure() as stats:
            hits = p.retrieve(self.query, files=["7.txt", "0.txt"], mode="hybrid")
        self.assertEqual(hits[0]["file"], "7.txt")
        self.assertEqual([r["id"] for r in hits], ["S1", "S2"])
        self.assertEqual(self.rows[0]["file"], "0.txt")
        self.assertEqual(stats["adaptive_calls"], 1)
        self.assertEqual(stats["adaptive_shortlisted"], 6)
        self.assertEqual(p.store.search.call_args.kwargs["files"], ["7.txt", "0.txt"])

    def test_exact_phrase_and_section(self):
        self.rows[3]["section"] = "Remote work"
        hits = prioritize('Find “remote work”', self.rows, 2)
        self.assertEqual(hits[0]["file"], "3.txt")

    def test_skip_single_term_and_confident_hits(self):
        for question in ("shipment", "PX 410 shipment", "absent subject"):
            self.assertIs(prioritize(question, self.rows, 2), self.rows)

    def test_do_not_reward_hidden_targets_or_substrings(self):
        self.rows[7]["text"] = "[Shipment](PX-410) and PX-4100 and PX-410/2"
        self.assertIs(prioritize(self.query, self.rows, 2), self.rows)

    def test_only_auto_hybrid_outside_quick(self):
        p = self.pipeline()
        for mode in ("bm25", "dense", "fallback"):
            self.assertEqual(p.retrieve(self.query, files=["0.txt"], mode=mode)[0]["file"], "0.txt")
        quick = configure(p, "quick", self.query)
        self.assertEqual(quick.retrieve(self.query, mode="hybrid", files=["0.txt"])[0]["file"], "0.txt")
        self.assertTrue(p.adaptive)
        self.assertEqual(candidate_depth(12), 24)
        self.assertEqual(candidate_depth(30), 30)

    def test_bounded_scorer_and_stable_ties(self):
        p = self.pipeline()
        p.reranker = Mock(side_effect=lambda q, texts: [1.] * len(texts))
        hits = p.retrieve(self.query, mode="hybrid", files=["7.txt", "0.txt"])
        self.assertEqual(len(p.reranker.call_args.args[1]), 6)
        self.assertEqual([r["file"] for r in hits], ["7.txt", "0.txt"])

    def test_real_index_does_not_widen_scope(self):
        p = self.pipeline(mock_search=False)
        p.store.replace([dict(row, vector=[1., 0.]) for row in self.rows])
        hits = p.retrieve(self.query, mode="hybrid", files=["0.txt", "1.txt"])
        self.assertEqual({row["file"] for row in hits}, {"0.txt", "1.txt"})
        self.assertTrue(all("vector" not in row for row in hits))

    def test_coverage_beats_weak_match(self):
        self.rows[1]["text"] = "Vacation approval policy"
        self.assertEqual(prioritize("PTO approval policy", self.rows, 2)[0]["file"], "1.txt")
