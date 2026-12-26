"""Bounded per-workspace measurements. No prompts, filenames or user IDs."""
from collections import deque
from math import ceil
from threading import Lock


class Timings:
    def __init__(self):
        self.samples = deque(maxlen=512)
        self.lock = Lock()

    def add(self, seconds):
        with self.lock:
            self.samples.append(round(seconds*1000, 2))

    def report(self):
        with self.lock:
            values = sorted(self.samples)
        return {"samples":len(values), **{f"p{n}_ms":values[ceil(len(values)*n/100)-1] if values else None
                                         for n in (50,95,99)}}


def check(pipeline, accounts, private):
    from . import model_management as models

    def probe(fn):
        try:
            return bool(fn())
        except Exception:
            return False

    result = {"index":probe(pipeline.store.ready)}
    if accounts:
        def database():
            with accounts.connection() as db:
                return db.execute("SELECT 1").fetchone()
        result["database"] = probe(database)
    if private:
        result["ollama_model"] = probe(lambda: models.inference_model() in models.tags())
        result["embeddings"] = probe(lambda: models.installed(models.embedding()))
    from .vector_cloud import backend
    return {"checks":result,"vector_store":backend(),"latency":pipeline.timings.report()}
