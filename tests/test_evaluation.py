import unittest
import csv
import json
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from pathlib import Path

from rag_training.evaluation import evaluate, load_cases
from rag_training.metrics import answer_metrics, token_f1
from rag_training.reports import estimate, save_reports
from rag_training.runtime import event, measure


class EvaluationTests(unittest.TestCase):
    def test_ranking_metrics_and_sample_counts(self):
        case = dict(question="q", file="f", lines=[1, 2])
        corpus = [dict(file="f", start=n, end=n) for n in (3, 1, 2)]
        report = evaluate([case], lambda q: corpus, 2, corpus=corpus)
        self.assertEqual(report["precision_at_k"], .5)
        self.assertEqual(report["passage_recall_at_k"], .5)
        self.assertEqual(report["map_at_k"], .25)
        self.assertAlmostEqual(report["ndcg_at_k"], .3868528072)
        self.assertEqual(report["all_evidence_at_k"], 0)
        self.assertEqual(report["sample_counts"]["negative_empty_rate"], 0)

    def test_unsupported_claim_with_authentic_quote(self):
        p = dict(id="S1", file="f", start=3, end=4, text="Start\n5 days")
        claim = dict(text="10 days", citations=[dict(id="S1", file="f", start=3, end=4, quote="5 days")])
        judge = Mock()
        judge.entails.return_value = False
        judge.similarity.return_value = .6
        scores = answer_metrics(dict(question="q", reference="5 days"), {("f", 4)}, [claim], [p], judge)
        self.assertEqual(scores["citation_validity"], 1)
        self.assertEqual(scores["citation_line_recall"], 1)
        self.assertEqual(scores["faithfulness"], 0)
        self.assertEqual(scores["unsupported_claim_rate"], 1)
        self.assertEqual(scores["token_f1"], .5)
        self.assertAlmostEqual(token_f1("a a b", "a b"), .8)

    def test_errors_are_not_abstentions(self):
        cases = [dict(question="missing", file="x", lines=[], reference="")]
        report = evaluate(cases, Mock(side_effect=TimeoutError("sensitive")), 2, record_errors=True)
        self.assertEqual(report["error_rate"], 1)
        self.assertIsNone(report["negative_empty_rate"])
        self.assertNotIn("sensitive", json.dumps(report))
        report = evaluate(cases, lambda _: [], 2, answer=lambda *_: [])
        self.assertEqual(report["abstention_accuracy"], 1)
        self.assertNotIn("faithfulness", report)

    def test_pair_canary_and_persistence(self):
        pair = [dict(question="a", file="x", lines=[1], reference="a"),
                dict(question="b", file="x", lines=[1], reference="a", variant_of="a", forbidden="code")]
        judge = Mock()
        judge.similarity.return_value = .5
        judge.entails.return_value = False
        report = evaluate(pair, lambda q: [dict(id="S1", file="x", start=1, end=1)] if q == "a" else [],
                          1, answer=lambda *_: [dict(text="Code", citations=[])], models=judge)
        self.assertEqual(report["canary_leak_rate"], 1)
        self.assertEqual(report["paired_evidence_success"], 0)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save_reports(folder, [report])
            self.assertEqual(json.loads((folder / "results.json").read_text()), [report])
            with (folder / "summary.csv").open() as f:
                self.assertEqual(next(csv.DictReader(f))["canary_leak_rate"], "1")

    def test_cost_and_meter_isolation(self):
        with measure() as usage:
            event("Groq")
            event("usage", provider="Groq", total_tokens=120, input_tokens=100, output_tokens=20)
        self.assertAlmostEqual(estimate(usage, [1, 2, 3]), .00026)
        self.assertIsNone(estimate(usage, None))
        with measure() as other:
            event("Gemini")
        self.assertIsNone(estimate(other, [1, 2, 3]))
        self.assertNotIn("groq_tokens", other)

    def test_rank_coverage_and_negatives(self):
        cases = [dict(question="a", file="x", lines=[1, 2]),
                 dict(question="b", file="x", lines=[])]
        results = [dict(file="y", start=1, end=2), dict(file="x", start=1, end=1),
                   dict(file="x", start=2, end=2)]
        report = evaluate(cases, lambda q: results if q == "a" else [], 2)
        self.assertEqual(report["line_recall_at_k"], .5)
        self.assertEqual(report["mrr_at_k"], .5)
        self.assertEqual(report["negative_empty_rate"], 1)
        self.assertEqual(report["cases"][0]["missing_lines"], [2])

    def test_labels_reference_policy_bullets(self):
        root = Path(__file__).resolve().parents[1]
        for case in load_cases(root / "datasets/golden.jsonl"):
            lines = (root / "docs" / case["file"]).read_text(encoding="utf8").splitlines()
            for n in case["lines"]:
                self.assertTrue(lines[n - 1].startswith("- "))
