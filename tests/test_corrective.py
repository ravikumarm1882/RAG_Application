import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training.evaluation import evaluate
from rag_training.pipeline import RAGPipeline


def verdict(status, *ids):
    return dict(status=status, ids=list(ids))


class CorrectiveTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "a.txt").write_text("Starter costs $29")
        (root / "b.txt").write_text("Pro costs $149")
        self.review = Mock()
        self.plan = Mock(return_value=["Starter", "Pro"])
        self.generate = Mock(return_value={"claims": []})
        self.rag = RAGPipeline(root / ".index", embedder=lambda _: [1., 0.],
                               embedding_model="fixture", generator=self.generate,
                               corrective=True, assessor=self.review, rewriter=self.plan)
        self.rag.index(root)

    def test_partial_decomposes_and_preserves_citations(self):
        self.review.side_effect = [verdict("partial", "S1"), verdict("sufficient", "S2", "S1")]
        self.generate.return_value = {"claims": [
            dict(text="Pro costs $149", evidence=[dict(id="S1", quote="$149")])
        ]}
        question = "Compare Starter with premium"
        claim, = self.rag.ask(question, mode="bm25")
        self.assertEqual(claim["citations"][0]["file"], "b.txt")
        self.plan.assert_called_once_with(question)
        self.assertEqual(self.review.call_args.args[0], question)
        self.assertEqual(len(self.review.call_args.args[1]), 2)
        self.assertEqual(self.generate.call_args.args[0], question)

    def test_empty_initial_search_and_bounded_plan(self):
        self.plan.return_value = ["", "  COMPARE  ", "Starter", "starter", "Pro", "extra"]
        self.review.return_value = verdict("insufficient")
        with patch.object(self.rag, "_search", wraps=self.rag._search) as search:
            self.assertFalse(self.rag.ask("compare", mode="bm25"))
            self.assertEqual([c.args[0] for c in search.call_args_list], ["compare", "Starter", "Pro"])
        self.generate.assert_not_called()
        self.review.assert_called_once()

    def test_conflict_stops_before_generation(self):
        self.review.return_value = verdict("conflicting", "S1", "S2")
        self.assertFalse(self.rag.ask("costs", mode="bm25"))
        self.plan.assert_not_called()
        self.generate.assert_not_called()

    def test_no_new_evidence_stops_without_regrading(self):
        self.review.return_value = verdict("insufficient")
        self.assertFalse(self.rag.ask("costs", mode="bm25"))
        self.review.assert_called_once()
        self.generate.assert_not_called()

    def test_malformed_review_and_plan_fail_closed(self):
        for result in [None, verdict("sufficient"), verdict("sufficient", "S9"),
                       verdict("sufficient", "S1", "S1"), verdict("unknown")]:
            self.review.return_value = result
            with self.assertRaisesRegex(RuntimeError, "Invalid evidence"):
                self.rag.ask("Starter", mode="bm25")
        self.plan.return_value = "not a list"
        with self.assertRaisesRegex(RuntimeError, "search plan"):
            self.rag.ask("unmatched", mode="bm25")
        self.generate.assert_not_called()

    def test_budget_does_not_drop_required_evidence(self):
        self.rag.context_tokens = 4096
        self.review.return_value = verdict("sufficient", "S1", "S2")
        with patch("rag_training.pipeline.fit_context", side_effect=lambda q, p, n: p[:1]):
            self.assertFalse(self.rag.ask("costs", mode="bm25"))
        self.plan.assert_not_called()
        self.generate.assert_not_called()

    def test_generation_change_cancels_review(self):
        self.review.return_value = verdict("sufficient", "S1")
        with patch.object(self.rag.store, "generation", side_effect=["old", "new"]):
            with self.assertRaisesRegex(RuntimeError, "Index changed"):
                self.rag.ask("Starter", mode="bm25")
        self.generate.assert_not_called()

    @patch("rag_training.providers._groq_json")
    def test_provider_rewrites_only_original_question(self, groq):
        rag = RAGPipeline(self.rag.index_path, embedding_model="fixture", corrective=True)
        groq.side_effect = [verdict("partial"), {"queries": ["Pro"]},
                            verdict("sufficient", "S1", "S2")]
        self.assertEqual(len(rag.retrieve("Starter", mode="bm25")), 2)
        self.assertEqual(json.loads(groq.call_args_list[1].args[1]), {"question": "Starter"})

    def test_abstention_metrics(self):
        self.review.return_value = verdict("insufficient")
        self.plan.return_value = []
        cases = [dict(question="Starter", file="a.txt", lines=[1]),
                 dict(question="Pro refunds", file="b.txt", lines=[])]
        report = evaluate(cases, lambda q: self.rag.retrieve(q, mode="bm25"), 2)
        self.assertEqual(report["negative_empty_rate"], 1)
        self.assertEqual(report["answerable_empty_rate"], 1)
        self.assertEqual(report["line_recall_at_k"], 0)
