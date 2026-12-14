"""Run the offline auto benchmarks without indexing private files in docs/."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temp:
        policy = Path(temp) / "policy"
        policy.mkdir()
        shutil.copyfile(root / "docs/observatory.md", policy / "observatory.md")
        results = Path(temp) / "results"
        command = [sys.executable, "-m", "rag_training"]
        for dataset in ("golden", "robustness", "accuracy", "linked/questions", "coverage/coverage"):
            linked = "/" in dataset
            subprocess.run(command + [
                "evaluate", "--offline-docs", str(Path("datasets") / Path(dataset).parent / "docs") if linked else str(policy),
                "--dataset", f"datasets/{dataset}.jsonl", "--k", "3" if linked else "2",
                "--answers", "--mode", "hybrid", "--strategy", "auto", "--results-dir", str(results)
            ], cwd=root, stdout=subprocess.DEVNULL, check=True)
        subprocess.run(command + [
            "quality", "--results-dir", str(results), "--thresholds", "quality/auto.json",
            "--output", ".rag/auto/quality.json",
        ], cwd=root, check=True)


if __name__ == "__main__":
    main()
