import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from rag_training.answer_modes import configure
from rag_training.pipeline import RAGPipeline


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.model = Mock(return_value={"claims": []})
        base = RAGPipeline(Path(root.name), strategy="auto", embedder=lambda _: [1., 0.],
                           embedding_model="fixture", generator=self.model)
        self.question = "Compare monthly prices of Starter and Pro."
        self.rag = configure(base, "deep", self.question)
        self.lines = Path("docs/observatory.md").read_text(encoding="utf8").splitlines()
        self.rows = [dict(id=f"S{i}", file=f"plan{i}.md", start=n, end=n, text=self.lines[n-1])
                     for i, n in enumerate((14, 20, 21), 1)]

    def test_recover_missing_price_and_preserve_sources(self):
        self.model.return_value = {"claims": [{"text": "Starter costs $149/month.",
            "evidence": [{"id": row["id"], "quote": row["text"]} for row in self.rows[:2]]}]}
        answer = self.rag.answer_passages(self.question, self.rows)
        self.assertEqual([c["citations"][0]["file"] for c in answer], ["plan1.md", "plan2.md"])
        self.assertIn("$29", answer[0]["text"])
        self.assertIn("$149", answer[1]["text"])

    def test_incident_reporting(self):
        answer = self.rag.answer_passages("When are customer data incidents reported?", self.rows)
        self.assertEqual([c["text"] for c in answer], [self.lines[20].strip()])

    def test_missing_or_conflicting_attribute(self):
        conflict = dict(self.rows[0], id="S4", text="Starter costs $99/month.")
        for rows in (self.rows[:1], self.rows + [conflict]):
            self.assertEqual(self.rag.answer_passages(self.question, rows), [])

    def test_multiple_attributes_require_both_subjects(self):
        rows = self.rows + [dict(id="S4", text=self.lines[18], file="plan1.md", start=19, end=19)]
        question = "Compare Starter and Pro by monthly prices and support response times."
        self.assertEqual(self.rag.answer_passages(question, self.rows), [])
        answer = self.rag.answer_passages(question, rows)
        self.assertEqual({r["id"] for c in answer for r in c["citations"]}, {"S1", "S2", "S4"})

    def test_incident_conflict_is_not_resolved_by_guessing(self):
        rows = self.rows + [dict(self.rows[-1], id="S4", text=self.lines[20].replace("72","24"))]
        self.assertEqual(self.rag.answer_passages("When are customer data incidents reported?", rows), [])

    def test_format_options_remain_private_and_request_local(self):
        from rag_training.preferences import Preferences, resolve
        settings = Preferences(format="steps", tone="academic", length="comprehensive",
                               language="Telugu", audience="expert", template="study", section="summary")
        before = self.rag.instructions
        custom = resolve(self.rag, settings)
        self.assertIn("Telugu", custom.instructions)
        self.assertIn("study", custom.instructions)
        self.assertEqual(self.rag.instructions, before)
