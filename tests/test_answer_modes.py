import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from rag_training.answer_modes import configure, fit_evidence
from rag_training.pipeline import RAGPipeline


class AnswerModeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rag = RAGPipeline(Path(tmp.name), strategy="auto", embedder=lambda q: [1., 0.],
                               embedding_model="fixture", generator=Mock())
        self.rag.instructions = "Use plain language."

    def test_policy_request_with_conversational_typo(self):
        question = "Ge me Policy details from the document"
        passage = dict(id="S1", file="rules.pdf", start=1, end=1,
                       text="Policy requires a signed form.")
        self.rag.generator.return_value = {"claims": [{"text": passage["text"],
            "evidence": [{"id": "S1", "quote": passage["text"]}]}]}
        self.assertTrue(self.rag.answer_passages(question, [passage]))
        self.assertFalse(self.rag.answer_passages("Ge me policy for contractors from the document", [passage]))

    def test_excerpts_preserve_scope_and_do_not_become_answers(self):
        question = "Ge me Policy details from the document"
        passage = dict(id="S1", file="rules.pdf", start=1, end=1, text="Policy requires a form.")
        local = configure(self.rag, "balanced", question)
        local.answer_sources = []
        local.store.search = Mock(return_value=[passage])
        local.generator.return_value = {"claims": []}
        self.assertEqual(local.ask(question, files=["rules.pdf"]), [])
        self.assertEqual(local.store.search.call_args.kwargs["question"], "Policy details")
        self.assertEqual(local.store.search.call_args.kwargs["files"], ["rules.pdf"])
        self.assertEqual(local.answer_sources, [passage])
        self.assertIsNone(self.rag.answer_sources)
        from rag_training.routing import NoModelCapacity
        local.generator.side_effect = NoModelCapacity()
        self.assertEqual(local.ask(question, files=["rules.pdf"]), [])
        self.assertEqual(local.answer_sources, [passage])
        with self.assertRaises(NoModelCapacity):
            self.rag.ask(question, files=["rules.pdf"])
        local.generator.side_effect = None
        local.ask("What is the policy for contractors?", files=["rules.pdf"])
        self.assertEqual(local.answer_sources, [])

    def test_request_framing_keeps_meaningful_terms(self):
        from rag_training.grounding import search_topic, relevant
        for question in ("GE policy", "Document retention policy", "Policy 123", "Details from the document"):
            self.assertEqual(search_topic(question), question)
        self.assertFalse(relevant("GE policy", "Policy"))
        self.assertFalse(relevant("Ge me Policy details from the document", "Policy", query=False))

    def test_profiles_are_request_local(self):
        modes = ["deep", "quick", "balanced"] * 4
        with ThreadPoolExecutor(3) as pool:
            requests = list(pool.map(lambda m: configure(self.rag, m, "policy"), modes))
        self.assertEqual([r.top_k for r in requests], [12, 3, 6] * 4)
        self.assertEqual(self.rag.instructions, "Use plain language.")
        self.assertIsNone(self.rag.reranker)
        self.assertIsNone(self.rag.answer_mode)
        self.assertTrue(all(r.store is self.rag.store for r in requests))

    def test_limits_and_selective_ranking(self):
        self.rag.top_k = 4
        quick = configure(self.rag, "quick", "policy", automatic_length=False)
        self.assertEqual(quick.instructions, self.rag.instructions)
        self.assertIsNone(configure(self.rag, "balanced", "policy").reranker)
        comparison = configure(self.rag, "balanced", "Compare plans")
        self.assertTrue(callable(comparison.reranker))
        self.assertEqual(comparison.candidate_k, 8)
        self.assertEqual(configure(self.rag, "deep", "policy").top_k, 8)
        self.rag.top_k = 12
        self.assertEqual(configure(self.rag, "deep", "policy").candidate_k, 24)

    def test_file_filter_and_diversity(self):
        self.rag.store.replace([dict(file=f, text="Policy " + f, start=1, end=1, vector=[1., 0.])
                                for f in ("one", "two", "three")])
        deep = configure(self.rag, "deep", "policy")
        hits = deep.retrieve("policy", files=["two"], mode="hybrid")
        self.assertEqual([p["file"] for p in hits], ["two"])
        self.assertNotIn("vector", hits[0])

    def test_context_keeps_ids_and_link_integrity(self):
        rows = [dict(id="S1", text="a" * 3500), dict(id="S2", text="b" * 3500),
                dict(id="S3", text="short")]
        self.assertEqual(fit_evidence("q", rows, "quick"), [rows[0], rows[2]])
        self.assertEqual(fit_evidence("q", rows, "deep"), rows)
        rows[0]["_chain"] = True
        self.assertEqual(fit_evidence("q", rows, "quick"), [])
        self.assertEqual(fit_evidence("q", [{"text": "x" * 19000}], "deep"), [])

    def test_deep_rejects_partially_supported_generation(self):
        passages = [dict(id="S1", file="a", text="Policy applies.", start=1, end=1)]
        self.rag.generator.return_value = {"claims": [
            dict(text="Policy applies.", evidence=[dict(id="S1", quote="Policy applies.")]),
            dict(text="Missing.", evidence=[dict(id="S1", quote="Missing.")])]}
        self.assertTrue(configure(self.rag, "balanced", "policy").answer_passages("policy", passages))
        self.assertEqual(configure(self.rag, "deep", "policy").answer_passages("policy", passages), [])

    def test_external_mode_is_not_configurable(self):
        self.rag.privacy = "cloud"
        with self.assertRaises(ValueError):
            configure(self.rag, "quick", "q")

    def test_quick_narrows_only_unique_matches(self):
        rows = [{"text": "Core hours are fixed."}, {"text": "Flexible benefits."}]
        question = "What are core hours?"
        self.assertEqual(fit_evidence(question, rows, "quick", question=question), rows[:1])
        self.assertEqual(fit_evidence(question, rows, "balanced", question=question), rows)
        rows.append({"text": "Core hours vary."})
        self.assertEqual(fit_evidence(question, rows, "quick", question=question), rows)

    def test_existing_settings_default_to_balanced(self):
        from rag_training.preferences import Preferences
        self.assertEqual(Preferences.model_validate_json('{"tone":"simple"}').answer_mode, "balanced")
