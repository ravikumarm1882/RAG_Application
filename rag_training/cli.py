import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from .pipeline import LEGACY_INDEX_PATH, RAGPipeline


NO_ANSWER = "I could not find enough evidence in the indexed documents."


def main():
    parser = argparse.ArgumentParser(
        prog="rag-training",
        description="Ask questions and cite local Markdown or text documents.",
    )
    commands = parser.add_subparsers(dest="command")
    index_command = commands.add_parser("index", help="Build the local document index.")
    index_command.add_argument("folder", type=Path)
    migrate_command = commands.add_parser("migrate-index", help="Import a previously saved JSON index.")
    migrate_command.add_argument("source", type=Path, nargs="?", default=LEGACY_INDEX_PATH)
    ask_command = commands.add_parser("ask", help="Answer a question using the indexed documents.")
    ask_command.add_argument("--json", action="store_true", help="Print a machine-readable answer.")
    ask_command.add_argument("question")
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 0
    load_dotenv(Path(".env"))
    pipeline = RAGPipeline()
    try:
        if args.command == "index":
            print(f"Indexed {pipeline.index(args.folder)} passage(s).")
            return 0
        if args.command == "migrate-index":
            print(f"Migrated {pipeline.migrate_index(args.source)} passage(s) to Qdrant.")
            return 0
        if not args.question.strip():
            ask_command.error("supply a non-empty question")
        claims = pipeline.ask(args.question.strip())
        if args.json:
            status = "answered" if claims else "insufficient_evidence"
            print(json.dumps({"status": status, "claims": claims}, indent=2))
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
                    print(f'[{source["id"]}] {source["file"]}:{source["start"]}-{source["end"]}'
                          f' - {json.dumps(source["quote"])}')
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0
