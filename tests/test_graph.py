import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training import RAGPipeline
from rag_training.evaluation import evaluate, load_cases
from rag_training.graph import PassageGraph, visible_text
from rag_training.local_eval import LocalModels


FIXTURE = Path(__file__).resolve().parents[1] / "datasets" / "linked"


def action(tool, *ids, query=""):
    return dict(tool=tool, ids=list(ids), query=query)


class GraphTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rag = RAGPipeline(self.root / ".index", embedding_model="fixture",
                               embedder=Mock(return_value=[1., 0.]), top_k=3,
                               strategy="graph", generator=Mock())
        self.rag.index(FIXTURE / "docs")

    def test_linked_benchmark(self):
        cases = load_cases(FIXTURE / "questions.jsonl")
        reports = {}
        for strategy in ("standard", "graph"):
            self.rag.strategy = strategy
            reports[strategy] = evaluate(cases, lambda q: self.rag.retrieve(q, mode="bm25"), 3)
        self.assertLess(reports["standard"]["line_recall_at_k"], 1)
        self.assertEqual(reports["graph"]["line_recall_at_k"], 1)
        self.assertEqual(reports["graph"]["negative_empty_rate"], 1)
        self.rag.generator.assert_not_called()

    def test_auto_follows_only_needed_links_and_honors_scope(self):
        self.rag.strategy = "auto"
        with patch.object(self.rag, "planner") as planner:
            result = self.rag.retrieve("Atlas incident SLA", mode="bm25")
            self.assertEqual([p["file"] for p in result], ["atlas.md", "orchid.md", "gold.md"])
            self.assertTrue(all(p["_chain"] for p in result))
            with patch.object(self.rag, "_graph", side_effect=AssertionError):
                scoped = self.rag.retrieve("Atlas incident SLA", mode="bm25", files=["atlas.md"])
                self.assertEqual([p["file"] for p in scoped], ["atlas.md"])
                self.rag.retrieve("Atlas Cedar", mode="bm25")
                self.rag.retrieve("inventory", mode="bm25")
            planner.assert_not_called()

    def test_auto_rejects_missing_bridge_and_preserves_full_path(self):
        self.rag.strategy = "auto"
        passages = self.rag.retrieve("Atlas incident SLA", mode="bm25")
        claims = []
        for p in passages:
            text = p["text"].splitlines()[-1]
            claims.append(dict(text=text, evidence=[dict(id=p["id"], quote=text)]))
        self.rag.generator.return_value = {"claims": [claims[0], claims[-1]]}
        self.assertEqual(self.rag.answer_passages("Atlas incident SLA", passages), [])
        self.rag.generator.return_value = {"claims": claims}
        self.assertEqual(len(self.rag.answer_passages("Atlas incident SLA", passages)), 3)

    def test_auto_requires_evidence_for_requested_group(self):
        self.rag.strategy = "auto"
        passage = dict(id="S1", file="policy.md", text="Paid leave is ten days.", start=1, end=1)
        self.assertEqual(self.rag.answer_passages("Paid leave for contractors?", [passage]), [])
        self.rag.generator.assert_not_called()
        passage["text"] += " Contractors have separate terms."
        self.rag.generator.return_value = {"claims": [dict(text="Paid leave is ten days.",
            evidence=[dict(id="S1", quote="Paid leave is ten days.")])]}
        self.assertEqual(self.rag.answer_passages("Paid leave for contractors?", [passage]), [])

    def test_auto_ignores_hidden_destinations(self):
        self.rag.strategy = "auto"
        for link in ("[Benefits](refund.md)", "[[Refund|Benefits]]"):
            passage = dict(id="S1", file="staff.md", text="Staff " + link, start=1, end=1)
            self.assertEqual(visible_text(passage["text"]), "Staff Benefits")
            self.assertEqual(self.rag.answer_passages("Staff refund", [passage]), [])
        self.rag.generator.assert_not_called()

    def test_multiline_chain_requires_actual_link_and_unique_answer(self):
        self.rag.strategy = "auto"
        a = dict(file="north.md", text="North staff.\nNorth uses [Team](team.md).", start=1, end=2)
        b = dict(file="team.md", text="Office hours vary.\nDelivery takes three days.", start=1, end=2)
        query = "North delivery"
        path = PassageGraph([a, b]).chain(query, a, 2)
        extract = LocalModels.__new__(LocalModels).extract
        answer = extract(query, path)
        self.rag.generator.return_value = answer
        claims = self.rag.answer_passages(query, path)
        self.assertEqual([c["text"] for c in claims], [a["text"].splitlines()[1], b["text"].splitlines()[1]])
        answer["claims"][0] = dict(text="North staff.", evidence=[dict(id="S1", quote="North staff.")])
        self.assertEqual(self.rag.answer_passages(query, path), [])
        path[-1]["text"] += "\nExpress delivery takes one day."
        self.assertEqual(extract(query, path), {"claims": []})

    def test_auto_rejects_ambiguous_edges_and_cycles(self):
        a = dict(file="a.md", text="A [[B]] [[C]]", start=1, end=1)
        b = dict(a, file="b.md", text="[[A]]")
        c = dict(a, file="c.md", text="Response target")
        graph = PassageGraph([a, b, c])
        self.assertEqual(graph.chain("A response", a, 3), [])
        self.assertEqual(PassageGraph([a, b]).chain("A response", a, 3), [])

    def test_cycles_anchors_and_unknown_targets(self):
        a = dict(file="sub/a.md", text="[b](../b.md#terms) [bad](https://x) [[missing]]",
                 start=1, end=1)
        b = dict(file="b.md", text="[a](sub/a.md)", section="B > Terms", start=2, end=2)
        other = dict(b, text="Another section", section="B", start=1, end=1)
        graph = PassageGraph([a, other, b])
        results = graph.expand([a], 6)
        self.assertEqual([p["text"] for p in results], [a["text"], b["text"]])

    def test_ambiguous_entity(self):
        a = dict(file="a.md", text="[[Support]]", start=1, end=1)
        b = dict(file="b.md", text="Email", section="Support", start=1, end=1)
        c = dict(b, file="c.md", text="Phone")
        self.assertEqual(list(PassageGraph([a, b, c]).neighbors(a)), [])

    def test_refresh_after_replacement(self):
        self.assertEqual(len(self.rag.retrieve("Atlas", mode="bm25")), 3)
        (self.root / "atlas.md").write_text("Atlas [[Gold Support]]")
        self.rag.index(self.root)
        self.assertEqual(len(self.rag.retrieve("Atlas", mode="bm25")), 1)

    @patch("rag_training.providers._groq_json")
    def test_agent_chain_and_final_citations(self, provider):
        self.rag.strategy = "agent"
        provider.side_effect = [action("follow", "S1"), action("follow", "S2"),
                                action("finish", "S1", "S2", "S3")]
        self.rag.generator.return_value = {"claims": [
            dict(text="Four hours", evidence=[dict(id="S3", quote="four hours")])
        ]}
        claim, = self.rag.ask("Atlas incident SLA", mode="bm25")
        self.assertEqual(claim["citations"][0]["file"], "gold.md")
        self.assertEqual(provider.call_count, 3)
        self.assertEqual(len(json.loads(provider.call_args.args[1])["passages"]), 3)

    def test_local_lookup_and_stop(self):
        self.rag.strategy = "agent"
        self.rag.embedder.reset_mock()
        self.rag.planner = Mock(side_effect=[action("lookup", query="Cedar"), action("finish", "S1")])
        result, = self.rag.retrieve("Unknown", mode="bm25")
        self.assertEqual(result["file"], "cedar.md")
        self.rag.embedder.assert_not_called()

    def test_bounds_and_invalid_actions(self):
        self.rag.strategy = "agent"
        self.rag.planner = Mock(side_effect=[action("follow", "S1"), action("follow", "S2"),
                                             action("lookup", query="Cedar")])
        self.assertFalse(self.rag.ask("Atlas", mode="bm25"))
        self.assertEqual(self.rag.planner.call_count, 3)
        for invalid in (action("shell"), action("follow", "S99"), action("lookup", query="x" * 257)):
            self.rag.planner = Mock(return_value=invalid)
            with self.assertRaisesRegex(RuntimeError, "Invalid agent"):
                self.rag.ask("Atlas", mode="bm25")
        self.rag.generator.assert_not_called()

    def test_repeat_and_abstain(self):
        self.rag.strategy = "agent"
        self.rag.planner = Mock(return_value=action("follow", "S1"))
        self.assertFalse(self.rag.ask("Atlas", mode="bm25"))
        self.assertEqual(self.rag.planner.call_count, 2)
        self.rag.planner = Mock(return_value=action("abstain"))
        self.assertFalse(self.rag.ask("Atlas", mode="bm25"))
        self.rag.generator.assert_not_called()
        for strategy in ("agent", "auto"):
            with self.assertRaises(ValueError):
                RAGPipeline(strategy=strategy, corrective=True)
