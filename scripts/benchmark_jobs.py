"""Time isolated SQLite scheduling with synthetic owners. No application data or model calls."""
import json
import os
from pathlib import Path
from statistics import median
import tempfile
import time
from unittest.mock import patch

from rag_training.job_queue import Queue


def benchmark():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, clear=True):
        queue = Queue(path=Path(tmp)/"test.db")
        for i in range(128):
            queue.push(str(i), str(i % 8), "default", "fixture")
        samples, owners = [], []
        for _ in range(128):
            start = time.perf_counter()
            row = queue.claim()
            if not row or not queue.update(row, "complete", percent=100):
                raise RuntimeError("Lost job")
            samples.append((time.perf_counter()-start)*1000)
            owners.append(row["owner"])
        if queue.claim() or len(set(owners[:8])) != 8:
            raise RuntimeError("Fairness or completion failed")
        return dict(jobs=len(samples), owners=8, median_ms=round(median(samples), 2),
                    p95_ms=round(sorted(samples)[121], 2))


if __name__ == "__main__":
    print(json.dumps(benchmark()))
