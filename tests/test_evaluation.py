import unittest
from pathlib import Path

from rag_training.evaluation import evaluate, load_cases


class EvaluationTests(unittest.TestCase):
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
