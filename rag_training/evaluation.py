"""Retrieval metrics based on coverage of annotated source lines."""

import json
from math import ceil
from statistics import mean
from time import perf_counter


def load_cases(path):
    cases = []
    for number, row in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not row.strip():
            continue
        case = json.loads(row)
        if (not isinstance(case, dict)
                or not all(isinstance(case.get(k), str) and case[k].strip()
                           for k in ("question", "file"))
                or not isinstance(case.get("lines"), list)
                or any(type(n) is not int or n < 1 for n in case["lines"])):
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
        expected = set(case["lines"])
        missing = expected.copy()
        first = 0
        for rank, passage in enumerate(results, 1):
            if passage["file"] != case["file"]:
                continue
            covered = {n for n in missing if passage["start"] <= n <= passage["end"]}
            if covered:
                first = first or rank
                missing -= covered
        if expected:
            missed += int(not results)
            recalls.append(1 - len(missing) / len(expected))
            reciprocal.append(1 / first if first else 0)
        else:
            negatives.append(not results)
        details.append(dict(question=case["question"], first_hit=first or None,
                            missing_lines=sorted(missing), returned=len(results)))
    return {
        "k": k, "answerable": len(recalls), "unanswerable": len(negatives),
        "line_recall_at_k": mean(recalls) if recalls else None,
        "mrr_at_k": mean(reciprocal) if reciprocal else None,
        "negative_empty_rate": mean(negatives) if negatives else None,
        "answerable_empty_rate": missed / len(recalls) if recalls else None,
        "p95_ms": round(sorted(times)[ceil(.95 * len(times)) - 1], 2),
        "cases": details,
    }
