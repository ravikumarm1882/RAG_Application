"""Compare legacy and adaptive hybrid retrieval using only bundled fixtures."""
import argparse
import json
import shutil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from rag_training.evaluation import evaluate, load_cases
from rag_training.local_eval import EMBED, LocalModels
from rag_training.pipeline import RAGPipeline

ROOT = Path(__file__).resolve().parents[1]


def challenge(folder):
    """Similar terms in conflicting orders and near-identical product codes."""
    cases = []
    for i, (topic, other) in enumerate([
        ("travel expense", "expense travel"), ("delivery window", "window delivery"),
        ("support level", "level support"), ("return period", "period return"),
    ]):
        code = f"PX-{410+i}"
        name = f"entry-{i}.txt"
        (folder / name).write_text(f"{code}: {topic} rules apply for seven days.", encoding="utf8")
        for j in range(3):
            (folder / f"notice-{i}-{j}.txt").write_text(
                f"Where can I find the {other} rules for PX {410+i}? See section {j}.",
                encoding="utf8")
        cases.extend([
            dict(question=f"Where can I find the {topic} rules for {code}?", file=name, lines=[1]),
            dict(question=f'Where can I find the "{topic}" rules?', file=name, lines=[1]),
        ])
    return cases


def compare(folder, cases, encoder, k):
    with TemporaryDirectory() as tmp:
        p = RAGPipeline(Path(tmp)/"index", top_k=k, strategy="auto",
                        embedder=encoder.embed, embedding_model=EMBED)
        if p.privacy != "private":
            raise RuntimeError("Use PRIVACY_MODE=private for the offline benchmark.")
        p.index(folder)
        corpus = [row.payload for row in p.store.snapshot(with_vectors=False)[1]]
        results = {}
        for label, enabled in (("baseline", False), ("adaptive", True)):
            p.adaptive = enabled

            def search(question):
                return p.retrieve(question, mode="hybrid")

            for case in cases:
                search(case["question"])
            runs = [evaluate(cases, search, k, corpus=corpus) for _ in range(5)]
            report = runs[0]
            results[label] = {key: report[key] for key in (
                "k", "answerable", "unanswerable", "line_recall_at_k", "passage_recall_at_k",
                "mrr_at_k", "all_evidence_at_k", "negative_empty_rate", "p50_ms", "p95_ms")}
            results[label]["adaptive_calls"] = report.get("adaptive_calls", 0)
            for key in ("p50_ms", "p95_ms"):
                results[label][key] = median(run[key] for run in runs)
            results[label]["mean_ranking_ms"] = round(median(
                run["ranking_ms"] / len(cases) for run in runs), 3)
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    encoder = LocalModels(False)
    reports = {}
    with TemporaryDirectory() as tmp:
        policy = Path(tmp)/"policy"
        policy.mkdir()
        shutil.copyfile(ROOT/"docs/observatory.md", policy/"observatory.md")
        questions = [row for name in ("golden", "accuracy", "robustness")
                     for row in load_cases(ROOT/f"datasets/{name}.jsonl")]
        reports["policy"] = compare(policy, questions, encoder, 2)
        for folder, name in (("linked", "questions"), ("coverage", "coverage")):
            path = ROOT/"datasets"/folder
            reports[folder] = compare(path/"docs", load_cases(path/f"{name}.jsonl"), encoder, 3)
        stress = Path(tmp)/"stress"
        stress.mkdir()
        reports["identifiers"] = compare(stress, challenge(stress), encoder, 2)
    print(json.dumps(reports, indent=2))
    if args.check:
        for label, pair in reports.items():
            for metric in ("line_recall_at_k", "passage_recall_at_k", "all_evidence_at_k"):
                if pair["adaptive"][metric] < pair["baseline"][metric]:
                    raise SystemExit(f"{label} regressed on {metric}")
        if reports["identifiers"]["adaptive"]["line_recall_at_k"] < 1:
            raise SystemExit("Missing exact identifier or phrase")


if __name__ == "__main__":
    main()
