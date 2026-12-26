"""Labeled, offline regression cases for accepting or withholding a cited answer."""
import json
from time import perf_counter

from rag_training.pipeline import RAGPipeline

# Expected decision, question, retrieved lines, candidate answer, citation.
# None means use the first source line verbatim.
CASES = [
    (True, "Leave allowance?", "Leave allowance: 20 days.", None, None),
    (True, "When is billing due?", "Invoices are due in 15 days.", "Invoices due within 15 days.", None),
    (True, "Pro price?", "Pro costs $1,200.", "Pro costs 1200 USD.", None),
    (True, "Are refunds allowed?", "Refunds are not allowed.", None, None),
    (True, "Ge me policy details from the document", "The policy requires written approval.", None, None),
    (True, "Invocie?", "Invoice due on receipt.", None, None),
    (True, "How many weeks are available for new employees?", "New employees receive 2 weeks.", None, None),
    (True, "Pro storage?", "Pro storage: 20 GB.\nBasic storage: 10 GB.", None, None),
    (True, "Annual leave?", "Annual leave: 20 days.\nAnnual leave: 20 days.", None, None),
    (True, "When is the renewal date?", "Renewal date: 2026-12-15.", None, None),
    (False, "Pro price?", "Pro costs $20. Basic costs $10.", "Pro costs $10.", None),
    (False, "Pro price?", "Basic costs $10.", "Pro costs $10.", None),
    (False, "Leave allowance?", "Leave allowance: 20 days.", "Leave allowance: 20 weeks.", None),
    (False, "Are refunds allowed?", "Refunds are not allowed.", "Refunds are allowed.", None),
    (False, "Are refunds allowed?", "Refunds are allowed.\nRefunds are not allowed.", None, None),
    (False, "Remote work?", "Remote work is prohibited.", "Remote work is permitted.", None),
    (False, "What is the policy for contractors?", "The policy requires approval.", None, None),
    (False, "Leave allowance?", "Leave allowance: 20 days.\nLeave allowance: 30 days.", None, None),
    (False, "When is the renewal date?", "Renewal date: 2026-12-15.", "Renewal date: 2026-15-12.", None),
    (False, "Which travel expenses are covered?", "Travel expenses are covered only for employees.",
     "Travel expenses are covered.", "Travel expenses are covered"),
    (False, "How much storage?", "Storage: 15 GB.", "Storage: 5 GB.", "5 GB"),
    (False, "When is the invoice due?", "Payment methods vary.", "Invoices are due immediately.", "Invented"),
]


def run():
    pipeline = RAGPipeline(strategy="auto", embedder=lambda _: [1., 0.], embedding_model="fixture")
    wrong_answers, wrong_abstentions = [], []
    start = perf_counter()
    for index, (expected, question, source, answer, quote) in enumerate(CASES, 1):
        quote = quote or source.splitlines()[0]
        output = {"claims": [dict(text=answer or quote, evidence=[dict(id="S1", quote=quote)])]}
        pipeline.generator = lambda *args: output
        rows = [dict(id="S1", file="fixture.txt", start=1, end=len(source.splitlines()), text=source)]
        actual = bool(pipeline.answer_passages(question, rows))
        if actual != expected:
            (wrong_answers if actual else wrong_abstentions).append(index)
    positives = sum(case[0] for case in CASES)
    return dict(supported=positives, unsupported=len(CASES)-positives,
                false_answers=wrong_answers, false_abstentions=wrong_abstentions,
                elapsed_ms=round((perf_counter()-start)*1000, 2))


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    if report["false_answers"] or report["false_abstentions"]:
        raise SystemExit("Evidence verification regression")
