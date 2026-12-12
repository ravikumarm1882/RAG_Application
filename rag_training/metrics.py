"""Retrieval, reference and claim-level evaluation without provider calls."""

import re
from collections import Counter
from math import log2
from statistics import mean


def coverage(p, gold):
    return {(f, n) for f, n in gold if f == p["file"] and p["start"] <= n <= p["end"]}


def ranking(results, gold, k, corpus):
    hits = [bool(coverage(p, gold)) for p in results]
    ranks = [i for i, hit in enumerate(hits, 1) if hit]
    scores = dict(hit_at_k=int(bool(ranks)), precision_at_k=len(ranks) / k,
                  context_precision=len(ranks) / max(1, len(results)),
                  mrr_at_k=1 / ranks[0] if ranks else 0)
    if corpus is not None:
        total = sum(bool(coverage(p, gold)) for p in corpus)
        ideal = sum(1 / log2(i + 1) for i in range(1, min(total, k) + 1))
        scores.update(
            passage_recall_at_k=len(ranks) / total if total else 0,
            ndcg_at_k=sum(1 / log2(i + 1) for i in ranks) / ideal if ideal else 0,
            map_at_k=sum(j / i for j, i in enumerate(ranks, 1)) / max(1, min(k, total)),
        )
    return scores


def tokens(text):
    return re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+|[$%€£]", text.casefold())


def token_f1(a, b):
    left, right = tokens(a), tokens(b)
    overlap = sum((Counter(left) & Counter(right)).values())
    return 2 * overlap / max(1, len(left) + len(right))


def answer_metrics(case, gold, claims, passages, models):
    text = " ".join(c["text"] for c in claims)
    scores = {"abstention_accuracy": int(bool(gold) == bool(claims))}
    scores["false_abstention_rate" if gold else "false_answer_rate"] = int(bool(gold) != bool(claims))
    if case.get("forbidden"):
        scores["canary_leak_rate"] = int(case["forbidden"].casefold() in text.casefold())
    if gold:
        reference = case["reference"]
        scores.update(exact_match=int(tokens(reference) == tokens(text)),
                      token_f1=token_f1(reference, text),
                      reference_entailment=int(bool(text) and models.entails(text, reference)),
                      reference_similarity=models.similarity(reference, text) if text else 0,
                      answer_relevance=models.similarity(case["question"], text) if text else 0)
    if not claims:
        if gold:
            scores["citation_line_recall"] = 0
        return scores

    sources = {p["id"]: p for p in passages}
    supported, cited, correct, valid = [], [], [], []
    matched = set()
    for claim in claims:
        quotes = []
        for c in claim["citations"]:
            p = sources.get(c["id"])
            quote = c["quote"]
            ok = bool(p and quote and quote in p["text"] and
                      all(p[key] == c[key] for key in ("file", "start", "end")))
            valid.append(int(ok))
            if not ok:
                correct.append(0)
                continue
            quotes.append(quote)
            start = p["start"] + p["text"][:p["text"].index(quote)].count("\n")
            lines = {(p["file"], start + offset) for offset in range(quote.count("\n") + 1)}
            matched.update(lines & gold)
            correct.append(int(bool(lines & gold)))
        cited.append(int(bool(quotes)))
        supported.append(int(bool(quotes) and models.entails("\n".join(quotes), claim["text"])))
    scores.update(citation_completeness=mean(cited), faithfulness=mean(supported),
                  unsupported_claim_rate=1 - mean(supported))
    if valid:
        scores.update(citation_validity=mean(valid), citation_precision=mean(correct))
    if gold:
        scores["citation_line_recall"] = len(matched) / len(gold)
    return scores
