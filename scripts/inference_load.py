"""Offline capacity check with fixed simulated model work."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from unittest.mock import patch

from rag_training import local_ai
from rag_training.runtime import measure


def run(slots):
    start = Barrier(8, timeout=10)
    lock = Lock()
    active = peak = 0

    def simulate(*args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(active, peak)
        time.sleep(0.04)
        with lock:
            active -= 1
        return {}

    def request(_):
        start.wait()
        with measure() as stats:
            local_ai.ollama_json("", "", {})
        return stats["inference_wait_ms"]

    capacity = local_ai.BoundedSemaphore(slots)
    with patch.object(local_ai, "_pool", return_value=capacity), patch.object(
        local_ai, "_infer", simulate
    ), patch.dict(os.environ, DOCGEMS_INFERENCE_WAIT_MS="5000"), ThreadPoolExecutor(8) as workers:
        before = time.monotonic()
        waits = list(workers.map(request, range(8)))
        elapsed = time.monotonic() - before
    if peak > slots or active or peak < 1:
        raise RuntimeError("Inference capacity violated")
    return dict(slots=slots, peak=peak, requests=len(waits),
                elapsed_ms=round(elapsed * 1000), max_wait_ms=max(waits))


if __name__ == "__main__":
    print(json.dumps([run(1), run(2)], indent=2))
