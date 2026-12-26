"""Deterministic source coverage and conflict checks with synthetic local files."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import json

from rag_training.comparison import compare
from rag_training.pipeline import RAGPipeline

# Each pair is labeled independently of the comparison output.
CASES = [
    ("Leave", "18 days", "24 days", True),
    ("Premium", "$800", "$950", True),
    ("Renewal", "2026-02-01", "2026-03-01", True),
    ("Maternity", "Included", "Excluded", True),
    ("Parking", "Allowed", "Not allowed", True),
    ("Approval", "Mandatory", "Optional", True),
    ("Storage", "5 GB", "5 GB", False),
    ("Eligibility", "12 days for interns", "12 days for employees", False),
    ("Support", "2 hours", "2 days", False),
    ("Allowance", "50.00", "50", False),
    ("Office", "South", "West", False),
    ("Travel", "Allowed", "Allowed", False),
]


def benchmark():
    docs = {f"{index}.txt": [f"{case[0]}: {case[index]}" for case in CASES] for index in (1, 2)}
    groups = {name: [dict(file=name, start=1, end=len(lines), text="\n".join(lines))]
              for name, lines in docs.items()}
    times = []
    for _ in range(30):
        start = perf_counter()
        data = compare(groups)
        times.append((perf_counter() - start)*1000)
    expected = {label for label, _, _, flag in CASES if flag}
    flagged = {row["topic"] for row in data["rows"] if row["status"] == "Possible conflict"}
    correct = total = 0
    for row in data["rows"]:
        for name, cell in zip(docs, row["cells"], strict=True):
            for ref in cell:
                total += 1
                correct += (ref["file"] == name and docs[name][ref["start"]-1] == ref["quote"]
                            and ref["quote"] == f'{row["topic"]}: {ref["value"]}')

    with TemporaryDirectory() as tmp:
        rag = RAGPipeline(Path(tmp)/"index", top_k=6, strategy="auto",
                          embedder=lambda _: [1., 0.], embedding_model="comparison-fixture")
        files = [f"policy-{i}.txt" for i in range(6)]
        rag.store.replace([dict(file=file, text="Annual leave policy " * (10-i),
                                vector=[1., 0.], start=j, end=j)
                           for i, file in enumerate(files) for j in range(1, 9)])
        q = "Compare annual leave"
        baseline = rag.retrieve(q, mode="hybrid", files=files)
        ranked = rag._comparison_sources(q, "hybrid", files)
    return dict(cases=len(CASES), citations=total, valid_citations=correct,
                expected_conflicts=len(expected), missed=sorted(expected-flagged),
                false_flags=sorted(flagged-expected), selected_files=len(files),
                pooled_files=len({p["file"] for p in baseline}),
                balanced_files=len({p["file"] for p in ranked}),
                median_matrix_ms=round(median(times), 3))


if __name__ == "__main__":
    report = benchmark()
    print(json.dumps(report, indent=2))
    if (report["missed"] or report["false_flags"]
            or report["citations"] != report["valid_citations"]
            or report["citations"] != 2 * report["cases"]
            or report["balanced_files"] != report["selected_files"]):
        raise SystemExit("Comparison regression")
