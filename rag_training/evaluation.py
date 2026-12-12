"""Retrieval metrics based on coverage of annotated source lines."""

import json
from math import ceil
from statistics import mean
from time import perf_counter

from .metrics import answer_metrics, coverage, ranking
from .runtime import measure


def valid_source(row):
    return (isinstance(row, dict) and isinstance(row.get("file"), str) and row["file"].strip()
            and isinstance(row.get("lines"), list)
            and all(type(n) is int and n > 0 for n in row["lines"]))


def load_cases(path):
    cases = []
    for number, row in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not row.strip():
            continue
        case = json.loads(row)
        if (not isinstance(case, dict)
                or not isinstance(case.get("question"), str) or not case["question"].strip()
                or not valid_source(case)
                or not isinstance(case.get("forbidden", ""), str)
                or not isinstance(case.get("variant_of", ""), str)
                or not isinstance(case.get("also", []), list)
                or not all(valid_source(row) for row in case.get("also", []))):
            raise ValueError(f"Invalid evaluation case at line {number}")
        cases.append(case)
    if not cases:
        raise ValueError("Empty evaluation dataset.")
    return cases


def evaluate(cases, retrieve, k, *, corpus=None, answer=None, models=None, record_errors=False):
    if k < 1:
        raise ValueError("k must be positive.")
    details = []
    if answer and any(not isinstance(c.get("reference"), str) or
                      (any(r["lines"] for r in [c, *c.get("also", [])]) and not c["reference"].strip())
                      for c in cases):
        raise ValueError("Answer evaluation requires reference strings for every case.")
    for case in cases:
        expected = {(row["file"], n) for row in [case, *case.get("also", [])] for n in row["lines"]}
        q = case["question"]
        scores = {}
        detail = dict(question=q, answerable=bool(expected), metrics=scores)
        if case.get("variant_of"):
            detail["variant_of"] = case["variant_of"]
        details.append(detail)
        with measure() as usage:
            detail["usage"] = usage
            phase = "retrieve"
            start = perf_counter()
            try:
                results = retrieve(q)[:k]
                elapsed = (perf_counter() - start) * 1000
                detail["retrieval_ms"] = elapsed
                if answer:
                    phase = "answer"
                    claims = answer(q, results)
                    detail["claims"] = claims
                    detail["answer_ms"] = (perf_counter() - start) * 1000 - elapsed
            except (RuntimeError, OSError, ValueError) as exc:
                if not record_errors:
                    raise
                detail["error"] = dict(stage=phase, type=type(exc).__name__)
                if phase == "retrieve":
                    continue
            finally:
                detail["elapsed_ms"] = (perf_counter() - start) * 1000
        missing = expected.copy()
        detail.update(first_hit=None, returned=len(results), ranking=[])
        for rank, p in enumerate(results, 1):
            hits = coverage(p, expected)
            if hits and not detail["first_hit"]:
                detail["first_hit"] = rank
            missing -= hits
            detail["ranking"].append(dict(file=p["file"], start=p["start"], end=p["end"],
                                          relevant=bool(hits)))
        detail["missing_lines"] = sorted(n for f, n in missing if f == case["file"])
        detail["missing_sources"] = [dict(file=f, line=n) for f, n in sorted(missing)]
        if expected:
            scores.update(ranking(results, expected, k, corpus))
            scores.update(line_recall_at_k=1 - len(missing) / len(expected),
                          all_evidence_at_k=int(not missing), answerable_empty_rate=int(not results))
        else:
            scores["negative_empty_rate"] = int(not results)
        if answer and "claims" in detail:
            detail["reference"] = case["reference"]
            scores.update(answer_metrics(case, expected, detail["claims"], results, models))

    by_question = {d["question"]: d for d in details}
    for d in details:
        if "variant_of" not in d:
            continue
        base = by_question.get(d["variant_of"])
        if not base or not base["answerable"] or not d["answerable"]:
            raise ValueError("variant_of must refer to an answerable question in this dataset.")
        if "error" in base or "error" in d:
            continue
        d["metrics"]["paired_evidence_success"] = min(
            base["metrics"]["all_evidence_at_k"], d["metrics"]["all_evidence_at_k"])
        if answer:
            d["metrics"]["paired_answer_success"] = min(
                base["metrics"]["reference_entailment"], d["metrics"]["reference_entailment"])
    total = len(details)
    if not total:
        raise ValueError("Empty evaluation dataset.")
    answerable = sum(d["answerable"] for d in details)
    failures = sum("error" in d for d in details)
    report = dict(k=k, answerable=answerable, unanswerable=total-answerable, failures=failures,
                  error_rate=failures / total, cases=details, sample_counts={})
    keys = {"line_recall_at_k", "mrr_at_k", "negative_empty_rate", "answerable_empty_rate"}
    for d in details:
        keys.update(d["metrics"])
    for key in sorted(keys):
        values = [d["metrics"][key] for d in details if key in d["metrics"]]
        report[key] = mean(values) if values else None
        report["sample_counts"][key] = len(values)
    for key in ("retrieval_ms", "answer_ms", "elapsed_ms"):
        times = sorted(d[key] for d in details if key in d)
        if times:
            prefix = {"retrieval_ms": "", "answer_ms": "answer_", "elapsed_ms": "total_"}[key]
            for p in (50, 95, 99):
                report[f"{prefix}p{p}_ms"] = round(times[ceil(p * len(times) / 100) - 1], 2)
    for key in sorted({key for d in details for key in d["usage"]}):
        report[key] = sum(d["usage"].get(key, 0) for d in details)
    return report
