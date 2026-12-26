import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from .grounding import confidence
from .runtime import answer_review
from .local_eval import EMBED, LocalModels
from .reports import benchmark as run_benchmark
from .pipeline import LEGACY_INDEX_PATH, RAGPipeline
from .ranking import MiniLM
from .quality import DEFAULT_RULES, dashboard, quality_gate
from .store import RETRIEVAL_MODES


NO_ANSWER = "I could not find enough evidence in the indexed documents."


def main():
    parser = argparse.ArgumentParser(
        prog="rag-training",
        description="Ask questions and cite local Markdown or text documents.",
    )
    commands = parser.add_subparsers(dest="command")
    view = commands.add_parser("dashboard", help="Build a private, standalone HTML evaluation dashboard.")
    gate = commands.add_parser("quality", help="Check latest results against thresholds and a baseline.")
    for command in (view, gate):
        command.add_argument("--results-dir", type=Path, default=Path(".rag/evaluations"),
                             help="Directory of runs or one results.json file.")
        command.add_argument("--thresholds", type=Path, default=DEFAULT_RULES)
    view.add_argument("--output", type=Path, default=Path(".rag/evaluations/dashboard.html"))
    gate.add_argument("--output", type=Path, default=Path(".rag/evaluations/quality.json"))
    gate.add_argument("--baseline", type=Path, help="Require exact configuration matches to this run.")
    index_command = commands.add_parser("index", help="Build the configured document index.")
    index_command.add_argument("folder", type=Path)
    index_command.add_argument("--index-path", type=Path, help="Explicit destination for a tenant index.")
    index_command.add_argument("--rebuild", action="store_true", help="Ignore saved document vectors.")
    migrate_command = commands.add_parser("migrate-index", help="Import a previously saved JSON index.")
    migrate_command.add_argument("source", type=Path, nargs="?", default=LEGACY_INDEX_PATH)
    ask_command = commands.add_parser("ask", help="Answer a question using the indexed documents.")
    ask_command.add_argument("--json", action="store_true", help="Print a machine-readable answer.")
    ask_command.add_argument("question")
    ask_command.add_argument("--context-tokens", type=int, help="Estimated total generation window.")
    ask_command.add_argument("--verify", choices=["quotes", "numbers", "semantic"], default="quotes",
                             help="Semantic verification adds one model call for surviving claims.")
    ask_command.add_argument("--mode", choices=RETRIEVAL_MODES, default="fallback")
    benchmark = commands.add_parser("evaluate", help="Measure retrieval against labeled questions.")
    benchmark.add_argument("--dataset", type=Path, default=Path("datasets/golden.jsonl"))
    selection = benchmark.add_mutually_exclusive_group()
    selection.add_argument("--mode", choices=RETRIEVAL_MODES, default="bm25")
    selection.add_argument("--compare-all", action="store_true",
                           help="Evaluate all modes, including embedding calls.")
    benchmark.add_argument("--k", type=int, default=5)
    benchmark.add_argument("--results-dir", type=Path, default=Path(".rag/evaluations"))
    benchmark.add_argument("--rates", type=float, nargs=3, metavar=("EMBED", "INPUT", "OUTPUT"),
                           help="USD per million embedding, model input and model output tokens.")
    benchmark.add_argument("--answers", action="store_true",
                           help="Evaluate answers with local judges. Uses the selected model unless --offline-docs is set.")
    benchmark.add_argument("--offline-docs", type=Path,
                           help="Build a temporary local MiniLM index and use extractive answers.")
    for command in (index_command, ask_command, benchmark):
        command.add_argument("--trace", action="store_true", help="Write structured trace events to stderr.")
    for command in (ask_command, benchmark):
        command.add_argument("--strategy", choices=["standard", "graph", "agent", "auto"], default="standard",
                             help="Auto follows named links and checks grounding. Agent enables model-planned actions.")
        command.add_argument("--index-path", type=Path, help="Choose a local index.")
        command.add_argument("--corrective", action="store_true",
                             help="Use model evidence review and up to two follow-up searches.")
        command.add_argument("--deadline", type=float, default=90, help="Query time budget in seconds.")
        command.add_argument("--rerank", action="store_true", help="Use local MiniLM scoring.")
        command.add_argument("--mmr-lambda", type=float, help="MMR relevance weight from 0 to 1.")
        command.add_argument("--candidate-k", type=int, default=20, help="Ranking pool size.")
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 0
    load_dotenv(Path(".env"))
    try:
        if args.command == "dashboard":
            count = dashboard(args.results_dir, args.output, args.thresholds)
            print(f"Saved {count} configurations to {args.output}")
            return 0
        if args.command == "quality":
            results = quality_gate(args.results_dir, args.thresholds, args.baseline, args.output)
            print(json.dumps(results, indent=2))
            return int(any(row["failed"] for row in results))
        options = {}
        if args.command in ("ask", "evaluate"):
            options = dict(strategy=args.strategy, corrective=args.corrective,
                           reranker=MiniLM() if args.rerank else None,
                           mmr_lambda=args.mmr_lambda, candidate_k=args.candidate_k,
                           strict_rerank=args.command == "evaluate")
        if getattr(args, "index_path", None) is not None:
            options["index_path"] = args.index_path
        if args.command == "ask":
            options.update(context_tokens=args.context_tokens, verify=args.verify)
        if args.command == "evaluate":
            options["cache_size"] = 0
            if args.offline_docs and (args.corrective or args.strategy == "agent" or args.index_path):
                benchmark.error("--offline-docs requires standard, auto or graph search without --corrective or --index-path")
            if args.offline_docs and args.rerank and not Path(".rag/models/ms-marco-MiniLM-L-12-v2").is_dir():
                benchmark.error("Cache the FlashRank MiniLM model before offline reranking.")
            models = LocalModels(args.answers) if args.offline_docs or args.answers else None
            with TemporaryDirectory() as temp:
                if args.offline_docs:
                    options.update(index_path=Path(temp) / "index", embedder=models.embed,
                                   embedding_model=EMBED, generator=models.extract)
                pipeline = RAGPipeline(top_k=args.k, trace=args.trace, deadline=args.deadline, **options)
                if not args.offline_docs:
                    from .vector_cloud import bind
                    bind(pipeline)
                if args.offline_docs:
                    pipeline.index(args.offline_docs)
                reports, folder = run_benchmark(args, pipeline, models)
            print(f"Saved evaluation to {folder}", file=sys.stderr)
            print(json.dumps(reports if args.compare_all else reports[0], indent=2))
            return int(any(r["failures"] or r["index_changed"] for r in reports))
        pipeline = RAGPipeline(top_k=6,
                               trace=getattr(args, "trace", False),
                               deadline=getattr(args, "deadline", 90), **options)
        from .vector_cloud import bind
        bind(pipeline)
        if args.command == "index":
            total = pipeline.index(args.folder, rebuild=args.rebuild)
            stats = pipeline.last_index_stats
            print(f"Indexed {total} passage(s). Embedded {stats['embedded']}, reused {stats['reused']}.")
            if stats["unchanged"]:
                print("Index unchanged.")
            return 0
        if args.command == "migrate-index":
            print(f"Migrated {pipeline.migrate_index(args.source)} passage(s) to Qdrant.")
            return 0
        if not args.question.strip():
            ask_command.error("supply a non-empty question")
        with answer_review() as review:
            claims = pipeline.ask(args.question.strip(), mode=args.mode)
        if args.json:
            status = "answered" if claims else "insufficient_evidence"
            result = {"status": status, "claims": claims}
            if review and args.strategy == "auto" and pipeline.privacy == "private":
                result["review"] = review
            if claims and args.strategy == "auto":
                result["evidence_confidence"] = confidence(claims)
            print(json.dumps(result, indent=2))
        elif not claims:
            print(NO_ANSWER)
        else:
            shown = set()
            for claim in claims:
                for source in claim["citations"]:
                    key = (source["id"], source["quote"])
                    if key in shown:
                        continue
                    shown.add(key)
                    start = source.get("quote_start", source["start"])
                    end = source.get("quote_end", source["end"])
                    print(f'[{source["id"]}] {source["file"]}:{start}-{end}'
                          f' - {json.dumps(source["quote"])}')
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0
