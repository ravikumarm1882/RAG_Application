"""Retrieval metrics based on coverage of annotated source lines."""

import json
from math import ceil
from statistics import mean
from time import perf_counter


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
                or not isinstance(case.get("also", []), list)
                or not all(valid_source(row) for row in case.get("also", []))):
            raise ValueError(f"Invalid evaluation case at line {number}")
        cases.append(case)
    if not cases:
        raise ValueError("Empty evaluation dataset.")
    return cases


def evaluate(cases, retrieve, k):
    if k < 1:
        raise ValueError("k must be positive.")
    recalls, reciprocal, negatives, times = [], [], [], []
    details = []
    missed = 0
    for case in cases:
        start = perf_counter()
        results = retrieve(case["question"])[:k]
        times.append((perf_counter() - start) * 1000)
        expected = {(row["file"], n) for row in [case, *case.get("also", [])] for n in row["lines"]}
        missing = expected.copy()
        first = 0
        for rank, passage in enumerate(results, 1):
            covered = {(file, n) for file, n in missing
                       if file == passage["file"] and passage["start"] <= n <= passage["end"]}
            if covered:
                first = first or rank
                missing -= covered
        if expected:
            missed += int(not results)
            recalls.append(1 - len(missing) / len(expected))
            reciprocal.append(1 / first if first else 0)
        else:
            negatives.append(not results)
        detail = dict(question=case["question"], first_hit=first or None,
                      missing_lines=sorted(n for f, n in missing if f == case["file"]),
                      returned=len(results))
        if case.get("also"):
            detail["missing_sources"] = [dict(file=f, line=n) for f, n in sorted(missing)]
        details.append(detail)
    return {
        "k": k, "answerable": len(recalls), "unanswerable": len(negatives),
        "line_recall_at_k": mean(recalls) if recalls else None,
        "mrr_at_k": mean(reciprocal) if reciprocal else None,
        "negative_empty_rate": mean(negatives) if negatives else None,
        "answerable_empty_rate": missed / len(recalls) if recalls else None,
        "p95_ms": round(sorted(times)[ceil(.95 * len(times)) - 1], 2),
        "cases": details,
    }
