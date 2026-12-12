import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rag_training.cli import main
from rag_training.quality import analyze, check, dashboard, issues, load_history, load_rules, quality_gate


class QualityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.first = dict(dataset="policy", dataset_sha256="version1", mode="hybrid",
                          created_utc="2026-01-01T00:00:00Z", line_recall_at_k=.98,
                          error_rate=0, cases=[dict(question="test", metrics={})])
        self.next = dict(self.first, created_utc="2026-01-02T00:00:00Z", line_recall_at_k=.92)
        self.rules = {"minimum": {"line_recall_at_k": .90},
                      "max_drop": {"line_recall_at_k": .03}, "max_increase": {"error_rate": 0}}
        self.config = self.write("rules.json", self.rules)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_chronological_and_unique(self):
        self.write("combined/results.json", [self.next, self.first])
        self.write("other/results.json", [self.first])
        data = analyze(load_history(self.root), self.rules)
        self.assertEqual(len(data), 2)
        self.assertEqual(data[1]["previous"], 0)
        self.assertTrue(data[1]["failed"])
        self.assertFalse(data[0]["failed"])

    def test_separate_configurations(self):
        for change in [dict(k=2), dict(strategy="graph"), dict(dataset_sha256="changed"),
                       dict(answers=True), dict(embedding_model="other")]:
            a, b = analyze([self.first, dict(self.next, **change)], self.rules)
            self.assertIsNone(b["previous"])
            self.assertFalse(b["failed"])

    def test_missing_and_boundary_values(self):
        for value in (None, True, .89, float("nan")):
            self.assertEqual(check(dict(self.next, line_recall_at_k=value), None,
                                   self.rules)[0]["status"], "fail")
        exact = dict(self.next, line_recall_at_k=.95)
        self.assertFalse(analyze([self.first, exact], self.rules)[1]["failed"])
        self.assertTrue(analyze([self.first, dict(exact, error_rate=.01)], self.rules)[1]["failed"])
        self.assertTrue(analyze([dict(exact, index_changed=True)], self.rules)[0]["failed"])
        with self.assertRaises(ValueError):
            load_rules(self.write("invalid.json", {"max_drop": {"score": -1}}))

    def test_gate_requires_baseline_coverage(self):
        baseline = self.write("base.json", [self.first, dict(self.first, mode="dense")])
        current = self.write("current.json", [self.first])
        dest = self.root / "checks.json"
        out = quality_gate(current, self.config, baseline, dest)
        self.assertTrue(out[-1]["failed"])
        self.assertEqual(out, json.loads(dest.read_text()))
        with self.assertRaises(ValueError):
            quality_gate(current, self.config, baseline, baseline)

    def test_cli_fails_on_regression(self):
        base = self.write("base.json", [self.first])
        current = self.write("results.json", [self.next])
        args = ["rag-training", "quality", "--results-dir", str(current), "--baseline", str(base),
                "--thresholds", str(self.config), "--output", str(self.root / "gate.json")]
        with patch("sys.argv", args), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(), 1)
            self.write("results.json", [self.first])
            self.assertEqual(main(), 0)

    def test_issue_labels_and_safe_rendering(self):
        self.assertEqual(issues({"error": {"stage": "answer"}}), ["Execution error"])
        self.assertIn("False answer", issues({"metrics": {"false_answer_rate": 1}}))
        self.assertIn("Unsupported claim", issues({"metrics": {"unsupported_claim_rate": .5}}))
        malicious = "</script><script>alert('data')</script>"
        self.first["cases"][0]["question"] = malicious
        self.write("results.json", [self.first])
        dest = self.root / "report.html"
        self.assertEqual(dashboard(self.root, dest, self.config), 1)
        html = dest.read_text(encoding="utf-8")
        self.assertNotIn(malicious, html)
        payload = html.split('id="data">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload)[0]["report"], self.first)
