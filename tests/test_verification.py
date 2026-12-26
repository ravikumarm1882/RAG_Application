from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import Mock

from rag_training.grounding import claim_issue, relevant
from rag_training.pipeline import RAGPipeline
from rag_training.runtime import answer_review
from scripts.check_verification import run


def candidate(text, quote):
    return dict(text=text, evidence=[dict(id="S1", quote=quote)])


def check(text, quote):
    return claim_issue(dict(text=text, citations=[dict(quote=quote)]))


class VerificationTests(TestCase):
    def setUp(self):
        self.pipeline = RAGPipeline(strategy="auto", generator=Mock(), embedder=lambda _: [1., 0.],
                                    embedding_model="fixture")

    def decide(self, question, source, *claims):
        self.pipeline.generator.return_value = dict(claims=list(claims))
        rows = [dict(id="S1", text=source, file="source.txt", start=1, end=2)]
        with answer_review() as review:
            result = self.pipeline.answer_passages(question, rows)
        return result, review

    def test_labeled_decisions(self):
        data = run()
        self.assertEqual(data["false_answers"], [])
        self.assertEqual(data["false_abstentions"], [])

    def test_adjacent_typo_is_limited(self):
        self.assertTrue(relevant("Invocie?", "Invoice"))
        self.assertFalse(relevant("Untied?", "United"))
        self.assertFalse(relevant("AB1243?", "AB1234"))

    def test_competing_quantities(self):
        for join in (" and ", "; ", "\n", ", "):
            quote = "Pro costs $20" + join + "Basic costs $10"
            self.assertEqual(check("Pro costs $10", quote), "quantity_mismatch")
            self.assertIsNone(check("Basic costs $10", quote))

    def test_qualifiers_and_clipped_quotes(self):
        source = "Travel is allowed only for employees."
        self.assertEqual(check("Travel is allowed only for contractors.", source), "qualification_missing")
        self.assertEqual(check("Travel is allowed.", source), "qualification_missing")
        quote = "Travel is allowed"
        self.assertEqual(self.decide("Travel?", source, candidate(quote, quote))[1],
                         {"reason": "incomplete_quote"})

    def test_conflicts_only_for_matching_subject(self):
        text = "Parking is allowed."
        claim = candidate(text, text)
        self.assertEqual(self.decide("Parking?", text+"\nParking is prohibited.", claim)[1],
                         {"reason": "conflicting_rules"})
        result, review = self.decide("Parking?", text+"\nOvernight parking is prohibited.", claim)
        self.assertTrue(result)
        self.assertEqual(review, {})

    def test_partial_answer_and_deep(self):
        quote = "Leave: 18 days."
        args = ("Leave?", quote, candidate(quote, quote), candidate("Leave: 30 days.", quote))
        result, review = self.decide(*args)
        self.assertEqual(len(result), 1)
        self.assertEqual(review, {"omitted": 1})
        self.pipeline.answer_mode = "deep"
        self.assertEqual(self.decide(*args), ([], {"reason": "partial_support"}))

    def test_unverified_source_is_not_in_metadata(self):
        quote = "Sensitive text"
        self.assertEqual(self.decide("Leave?", "Leave: 18 days", candidate(quote, quote)),
                         ([], {"reason": "invalid_citation"}))

    def test_concurrent_decisions_do_not_leak(self):
        def decide(with_hits):
            with answer_review() as review:
                rows = [dict(text="Travel", id="S1")] if with_hits else []
                self.pipeline.answer_passages("Leave?", rows)
                return review["reason"]

        with answer_review() as outer, ThreadPoolExecutor(4) as pool:
            results = list(pool.map(decide, [True, False]*10))
        self.assertEqual(results, ["question_coverage", "no_passages"]*10)
        self.assertEqual(outer, {})
