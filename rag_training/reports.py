"""Save complete evaluation runs and flat summaries outside version control."""

import csv
import json
import math
import os
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from uuid import uuid4

from .evaluation import evaluate, load_cases
from .local_eval import EMBED, REVISIONS
from .store import RETRIEVAL_MODES


def save_reports(folder, reports):
    folder.mkdir(exist_ok=True, parents=True)
    rows = [{k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
             for k, v in report.items() if not isinstance(v, (list, dict))}
            for report in reports]
    for name in ("results.json", "summary.csv"):
        tmp = folder / (name + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="") as out:
            if name.endswith("json"):
                json.dump(reports, out, indent=2, ensure_ascii=False, allow_nan=False)
            else:
                writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
                writer.writeheader()
                writer.writerows(rows)
        tmp.replace(folder / name)


def estimate(usage, rates):
    if not usage["provider_calls"]:
        return 0.0
    if not rates or usage.get("metered_calls") != usage["provider_calls"]:
        return None
    if usage.get("groq_tokens", 0) != usage.get("input_tokens", 0) + usage.get("output_tokens", 0):
        return None
    return sum(usage.get(key, 0) * rate for key, rate in zip(
        ("gemini_tokens", "input_tokens", "output_tokens"), rates)) / 1_000_000


def benchmark(args, pipeline, models):
    if args.rates and any(not math.isfinite(n) or n < 0 for n in args.rates):
        raise ValueError("Token rates must be nonnegative and finite.")
    cases = load_cases(args.dataset)
    modes = RETRIEVAL_MODES if args.compare_all else [args.mode]
    stamp = datetime.now(timezone.utc)
    folder = args.results_dir / (stamp.strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    generation, points = pipeline.store.snapshot(with_vectors=False)
    if not points:
        raise RuntimeError("No compatible index found for evaluation.")
    corpus = [p.payload for p in points]
    metadata = dict(created_utc=stamp.isoformat(), dataset=args.dataset.name,
                    package_version=version("rag-training"),
                    dataset_sha256=sha256(args.dataset.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                    index_generation=generation, passages=len(corpus),
                    embedding_model=pipeline.embedding_model, strategy=args.strategy,
                    corrective=args.corrective, reranker="MiniLM" if args.rerank else None,
                    mmr_lambda=args.mmr_lambda, candidate_k=max(args.k, args.candidate_k),
                    offline=bool(args.offline_docs), answers=args.answers)
    if models:
        metadata["local_models"] = REVISIONS if args.answers else {EMBED: REVISIONS[EMBED]}
    if args.answers:
        if args.offline_docs:
            metadata["generator"] = "extractive-MiniLM"
        elif pipeline.privacy == "private":
            from .model_management import configured
            metadata["generator"] = "ollama/" + configured()
        else:
            metadata["generator"] = os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b"
    reports = []
    for mode in modes:
        report = evaluate(cases, lambda q: pipeline.retrieve(q, mode=mode), args.k,
                          corpus=corpus, answer=pipeline.answer_passages if args.answers else None,
                          models=models, record_errors=True)
        report["index_changed"] = pipeline.store.generation() != generation
        report["usd_per_million"] = args.rates
        for detail in report["cases"]:
            detail["api_cost_usd"] = estimate(detail["usage"], args.rates)
        cost = estimate(report, args.rates)
        report["api_cost_usd"] = cost
        report["api_cost_per_query_usd"] = None if cost is None else cost / len(cases)
        reports.append({"mode": mode, **metadata, **report})
        save_reports(folder, reports)
        if report["index_changed"]:
            break
    return reports, folder
