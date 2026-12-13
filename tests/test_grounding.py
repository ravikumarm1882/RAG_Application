import json
import unittest
from unittest.mock import Mock, patch

from rag_training.grounding import confidence, fit_context, quantities_supported
from rag_training.pipeline import RAGPipeline
from rag_training.providers import CLAIMS_SCHEMA, OUTPUT_TOKENS, SYSTEM_PROMPT, generation_input


def passage(source, text):
    return dict(id=source, file="policy.md", start=1, end=2, text=text)


def claim(text, quote, source="S1"):
    return dict(text=text, evidence=[dict(id=source, quote=quote)])


class GroundingTests(unittest.TestCase):
    def test_auto_rejects_wrong_subject_and_preserves_paraphrases(self):
        rag = RAGPipeline(strategy="auto", generator=Mock())
        text = "Sick leave provides 10 paid days per year."
        for question in ("What is the parental leave allowance?",
                         "Can contractors exchange sick leave for cash payments?"):
            self.assertEqual(rag.answer_passages(question, [passage("S1", text)]), [])
        rag.generator.assert_not_called()
        text = "Invoices are due within 15 days."
        rag.generator.return_value = {"claims": [claim("Invoices due in 15 days", text)]}
        answer = rag.answer_passages("What is the payment deadline after billing?", [passage("S1", text)])
        self.assertEqual(len(answer), 1)
        self.assertEqual(confidence(answer), "partial")

    def test_currency_and_price_question(self):
        text = "Pro costs ₹500 monthly."
        generator = Mock(return_value={"claims": [claim(text, text), claim("Pro costs $500", text)]})
        rag = RAGPipeline(strategy="auto", generator=generator)
        result = rag.answer_passages("Pro price?", [passage("S1", text)])
        self.assertEqual([c["text"] for c in result], [text])

    def test_auto_rejects_clipped_quotes_negation_and_conflicting_numbers(self):
        rag = RAGPipeline(strategy="auto", generator=Mock())
        for text, quote, source in [
            ("5 days", "5 days", "15 days"),
            ("Refunds allowed", "Refunds not allowed", "Refunds not allowed"),
            ("allowed", "allowed", "Refunds not allowed"),
            ("30 days", "15 days", "15 days"),
        ]:
            rag.generator.return_value = {"claims": [claim(text, quote)]}
            self.assertEqual(rag.answer_passages(text, [passage("S1", source)]), [], text)
        source = "Invoices due in 15 days."
        rag.generator.return_value = {"claims": [claim(source, source)]}
        self.assertEqual(rag.answer_passages("Invoices due?", [
            passage("S1", source), passage("S2", "Invoices due in 30 days.")]), [])

    def test_quote_lines_and_deduplication(self):
        rag = RAGPipeline(strategy="auto", generator=Mock())
        text = "Invoices due in 15 days."
        item = claim(text, text)
        item["evidence"] *= 2
        rag.generator.return_value = {"claims": [item]}
        for first in ("Billing", text):
            answer = rag.answer_passages("Invoices due?", [passage("S1", first + "\n" + text)])
            self.assertEqual(confidence(answer), "direct")
            ref, = answer[0]["citations"]
            self.assertEqual(ref.get("quote_start"), None if first == text else 2)
            self.assertEqual(ref.get("quote_end"), None if first == text else 2)

    def test_auto_checks_cited_text_independently_of_retrieved_text(self):
        rag = RAGPipeline(strategy="auto", generator=Mock())
        rag.generator.return_value = {"claims": [claim("Paid leave", "Paid leave")]}
        self.assertEqual(rag.answer_passages("Remote work?", [
            passage("S1", "Remote work\nPaid leave")]), [])

    def test_exact_budget_skips_oversize_and_preserves_id(self):
        small = passage("S2", "short")
        large = passage("S1", "x" * 500)
        window = (OUTPUT_TOKENS + 256 + len(SYSTEM_PROMPT) + len(json.dumps(CLAIMS_SCHEMA))
                  + len(generation_input("q", [small])))
        self.assertEqual(fit_context("q", [large, small], window, len), [small])
        self.assertEqual(fit_context("q", [small], window - 1, len), [])
        with self.assertRaises(ValueError):
            fit_context("q", [small], 50, len)

    def test_skip_generation_when_nothing_fits(self):
        rag = RAGPipeline(generator=Mock(), context_tokens=3000)
        rag.retrieve = Mock(return_value=[passage("S1", "text")])
        with patch("rag_training.pipeline.fit_context", return_value=[]):
            self.assertEqual(rag.ask("question"), [])
        rag.generator.assert_not_called()

    def test_amounts_units_and_percentages(self):
        quote = "5 days, 99.9% uptime, $1,200.00, 25 GB and a 4-hour SLA"
        def supported(text):
            return quantities_supported(dict(text=text, citations=[dict(quote=quote)]))
        for text in ("5 days", "99.9 percent", "1200 USD", "25 GB", "4 hours"):
            self.assertTrue(supported(text), text)
        for text in ("10 days", "5 months", "99%", "€1200", "25 MB", "$5"):
            self.assertFalse(supported(text), text)

    def test_numeric_gate_uses_only_cited_quotes(self):
        quote = "Unused PTO up to 5 days rolls over."
        rag = RAGPipeline(verify="numbers", generator=Mock(return_value={"claims": [
            claim("Roll over 10 days", quote), claim("Roll over 5 days", quote),
            claim("Roll over 5 days", "invented"),
        ]}))
        rag.retrieve = Mock(return_value=[passage("S1", quote + " Sick leave is 10 days.")])
        self.assertEqual([c["text"] for c in rag.ask("PTO?")], ["Roll over 5 days"])

    @patch("rag_training.providers._groq_json")
    def test_batch_verdicts_and_conflicting_evidence(self, judge):
        quote = "Remote work requires approval."
        rag = RAGPipeline(verify="semantic", generator=Mock(return_value={"claims": [
            claim("Approval is optional.", quote), claim("Approval is required.", quote),
            claim("Managers approve requests.", quote), claim("No evidence", "invented"),
        ]}))
        rag.retrieve = Mock(return_value=[passage("S1", quote)])
        judge.return_value = {"verdicts": [
            dict(index=2, label="insufficient"), dict(index=1, label="supported"),
            dict(index=0, label="contradicted"),
        ]}
        self.assertEqual([c["text"] for c in rag.ask("remote?")], ["Approval is required."])
        judge.assert_called_once()
        review = json.loads(judge.call_args.args[1])
        self.assertEqual(len(review["claims"]), 3)
        self.assertEqual(review["sources"], {"S1": quote})

    @patch("rag_training.providers._groq_json")
    def test_verification_fails_closed(self, judge):
        rag = RAGPipeline(verify="semantic", generator=Mock())
        rag.retrieve = Mock(return_value=[passage("S1", "5 days")])
        rag.generator.return_value = {"claims": [claim("10 days", "5 days")]}
        self.assertEqual(rag.ask("leave?"), [])
        judge.assert_not_called()
        rag.generator.return_value = {"claims": [claim("5 days", "5 days")]}
        row = dict(index=0, label="supported")
        for rows in ([], [row, row], [dict(index=0, label="unknown")]):
            judge.return_value = {"verdicts": rows}
            with self.assertRaises(RuntimeError):
                rag.ask("leave?")
