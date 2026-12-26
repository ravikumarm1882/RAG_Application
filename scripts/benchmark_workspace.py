"""Measure local API paths and idle server shutdown without account data or AI calls."""
import json
import os
from pathlib import Path
from socket import socket
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from unittest.mock import patch

import httpx
import uvicorn

from rag_training.api import create_app
from rag_training.pipeline import RAGPipeline
from scripts.launch_docgems import Services, wait_ready


def measure(call, count=10):
    samples = []
    for _ in range(count):
        started = perf_counter()
        call()
        samples.append(round(1000 * (perf_counter() - started), 2))
    from math import ceil
    values = sorted(samples)
    return dict(first_ms=samples[0], median_ms=median(samples), max_ms=max(samples),
                **{f"p{p}_ms": values[ceil(count*p/100)-1] for p in (50,95,99)})


def benchmark(root):
    docs = root / "docs"
    docs.mkdir()
    for n in range(60):
        (docs / f"report-{n}.txt").write_text(f"Report {n}. Local policy allows {n} days of leave.")
    pipeline = RAGPipeline(root / "index", embedder=lambda _: [1., 0.], embedding_model="fixture")
    pipeline.index(docs)
    with patch.dict(os.environ, {"RAG_DOCS_DIR": str(docs)}, clear=True), patch(
            "rag_training.api.load_dotenv"), patch("rag_training.api.RAGPipeline", return_value=pipeline):
        app = create_app()
    with socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        service = Services.__new__(Services)
        server = service.server = uvicorn.Server(uvicorn.Config(
            app, log_level="error", timeout_keep_alive=3, timeout_graceful_shutdown=15))
        service.thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        service.thread.start()
        try:
            wait_ready(lambda: server.started, service.thread.is_alive, "Benchmark", timeout=15)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15) as client:
                client.get("/health").raise_for_status()

                def listing():
                    data = client.get("/v1/documents").raise_for_status().json()
                    if len(data["documents"]) != 60:
                        raise RuntimeError("Unexpected document count")

                def retrieval():
                    result = client.post("/v1/retrieve", json={"question": "leave policy", "mode": "bm25"})
                    if not result.raise_for_status().json():
                        raise RuntimeError("No results")

                report = {"library": measure(listing), "retrieval": measure(retrieval)}
        finally:
            start = perf_counter()
            service.stop_api(lambda _: None)
        report["idle_shutdown_ms"] = round(1000 * (perf_counter() - start), 2)
        return report


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(benchmark(Path(folder)), indent=2))
