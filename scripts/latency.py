"""Local golden-set benchmark. Run from the repository root."""
import argparse
import json
import os
import shutil
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from rag_training.metrics import coverage, ranking, token_f1
from rag_training.answer_modes import configure
from rag_training.pipeline import RAGPipeline
from rag_training.ranking import MiniLM
from rag_training.runtime import measure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", type=int, default=0)
    parser.add_argument("--answer-start", type=int, default=0,
                        help="Zero-based first case for generation. Retrieval still covers all cases.")
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--context", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--uncached", action="store_true")
    parser.add_argument("--answer-mode", choices=("quick", "balanced", "deep"),
                        help="Benchmark the private chat profile instead of manual ranking/context settings.")
    args = parser.parse_args()
    os.environ["PRIVACY_MODE"] = "private"
    cases = [json.loads(line) for line in Path("datasets/golden.jsonl").read_text().splitlines()]
    if not 0 <= args.answer_start <= args.answer_start + args.answers <= len(cases):
        parser.error("Choose a generation range within the golden dataset.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        docs = root / "docs"
        docs.mkdir()
        shutil.copy("docs/observatory.md", docs)
        base = RAGPipeline(root / "db", top_k=6 if args.answer_mode else 3, candidate_k=args.candidates,
                          cache_size=0 if args.uncached else 128,
                          strategy="auto" if args.answer_mode else "standard",
                          reranker=None if args.answer_mode else MiniLM(), strict_rerank=True, deadline=180)
        print("chunks", base.index(docs), "profile", args.answer_mode, flush=True)
        if base.reranker:
            base.reranker("warmup", ["one", "two"])
        rows = []
        for i, case in enumerate(cases):
            q = case["question"]
            rag = configure(base, args.answer_mode, q) if args.answer_mode else base
            start = perf_counter()
            with measure() as stats:
                passages = rag.retrieve(q, mode="hybrid")
                row = dict(retrieve_ms=(perf_counter()-start)*1000)
                gold = {(case["file"], n) for n in case["lines"]}
                if gold:
                    scores = ranking(passages, gold, rag.top_k, None)
                    row["full_retrieval"] = int(gold == set().union(*(coverage(p, gold) for p in passages)))
                    row.update(hit=scores["hit_at_k"], mrr=scores["mrr_at_k"])
                if args.answer_start <= i < args.answer_start + args.answers:
                    claims = rag.answer_passages(q, passages if args.answer_mode else passages[:args.context])
                    row["total_ms"] = (perf_counter()-start)*1000
                    if gold:
                        row["f1"] = token_f1(case["reference"], " ".join(c["text"] for c in claims))
                        cited = {(ref["file"], ref.get("quote_start"))
                                 for claim in claims for ref in claim["citations"]}
                        row["all_gold_lines"] = int(gold <= cited)
                    row["correct_abstention_decision"] = int(bool(claims) == bool(gold))
                row.update({k: v for k, v in stats.items() if k.endswith("_ms")})
                if "ttft_ms" in stats:
                    row["request_ttft_ms"] = row["retrieve_ms"] + stats["ttft_ms"]
            rows.append(row)
            repeat = perf_counter()
            repeated = rag.retrieve(q, mode="hybrid")
            if repeated != passages:
                raise RuntimeError("Repeated query changed ranking.")
            row["repeat_ms"] = (perf_counter() - repeat) * 1000
            if args.answer_start <= i < args.answer_start + args.answers:
                print(i, row, flush=True)
        print("means", {k: round(statistics.mean(r[k] for r in rows if k in r), 3)
                        for k in sorted(set().union(*rows))}, flush=True)


if __name__ == "__main__":
    main()
