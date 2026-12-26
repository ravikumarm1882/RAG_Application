"""Per-pipeline provider health and per-operation telemetry."""

import json
import math
import sys
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from uuid import uuid4


_stop = ContextVar("rag_stop", default=None)
_current = ContextVar("rag_operation", default=None)
_operations = ContextVar("operations", default=None)
_meter = ContextVar("rag_meter", default=None)
_review = ContextVar("rag_review", default=None)


@contextmanager
def answer_review():
    """Collect safe decision metadata across a single request's worker thread."""
    review = {}
    token = _review.set(review)
    try:
        yield review
    finally:
        _review.reset(token)


@contextmanager
def measure():
    stats = {"provider_calls": 0, "retries": 0, "fallbacks": 0}
    token = _meter.set(stats)
    try:
        yield stats
    finally:
        _meter.reset(token)


class Circuit:
    """Count exhausted calls, allowing one recovery probe after cooldown."""

    def __init__(self):
        self.lock = threading.Lock()
        self.failures = 0
        self.until = 0
        self.probing = False

    def enter(self):
        with self.lock:
            if self.probing or time.monotonic() < self.until:
                return None
            self.probing = bool(self.until)
            return self.until

    def finish(self, ticket, failed):
        with self.lock:
            if ticket != self.until:
                return  # A later call already opened or reset this circuit.
            self.probing = False
            if not failed:
                self.failures = self.until = 0
            else:
                self.failures += 1
                if self.failures >= 3:
                    self.until = time.monotonic() + 30


class Runtime:
    def __init__(self, trace=False, deadline=90):
        if not math.isfinite(deadline) or deadline <= 0:
            raise ValueError("deadline must be positive and finite.")
        self.trace = trace
        self.deadline = deadline
        self.circuits = {name: Circuit() for name in ("Gemini", "Groq")}


def active_privacy():
    state = _current.get()
    return getattr(state[0], "privacy", None) if state else None


def circuit(provider):
    state = _current.get()
    return state[0].circuits.get(provider) if state else None


def remaining():
    state = _current.get()
    return state[2] - time.monotonic() if state else math.inf


@contextmanager
def cancellation_scope():
    flag = threading.Event()
    token = _stop.set(flag)
    try:
        yield flag
    finally:
        _stop.reset(token)


def check_time():
    flag = _stop.get()
    if flag and flag.is_set():
        raise TimeoutError("Query stopped.")
    if remaining() <= 0:
        raise TimeoutError("Query deadline exceeded.")


def event(name, **fields):
    timings = _operations.get()
    if timings and name in timings and "elapsed_ms" in fields:
        timings[name].add(fields["elapsed_ms"] / 1000)
    review = _review.get()
    if review is not None:
        if name == "abstain":
            review.setdefault("reason", fields["reason"])
        elif name == "claims" and fields["generated"] > fields["accepted"]:
            review["omitted"] = fields["generated"] - fields["accepted"]
    stats = _meter.get()
    if stats is not None:
        if name in ("search", "ranking", "generation", "ttft", "inference_wait", "inference", "embedding", "dense", "lexical"):
            key = name + "_ms"
            stats[key] = stats.get(key, 0) + fields["elapsed_ms"]
        if name == "inference_busy":
            stats[name] = stats.get(name, 0) + 1
        if name == "adaptive_rank":
            for field in ("examined", "shortlisted"):
                key = "adaptive_" + field
                stats[key] = stats.get(key, 0) + fields[field]
            stats["adaptive_calls"] = stats.get("adaptive_calls", 0) + 1
        if name in ("Gemini", "Groq"):
            stats["provider_calls"] += 1
        elif name == "usage":
            key = fields["provider"].lower() + "_tokens"
            stats[key] = stats.get(key, 0) + fields["total_tokens"]
            stats["metered_calls"] = stats.get("metered_calls", 0) + 1
            if fields["provider"] == "Groq":
                for field in ("input_tokens", "output_tokens"):
                    value = fields.get(field)
                    if type(value) is int and value >= 0:
                        stats[field] = stats.get(field, 0) + value
        elif name in ("retry", "fallback"):
            stats[{"retry": "retries", "fallback": "fallbacks"}[name]] += 1
    state = _current.get()
    if state and state[0].trace:
        # Callers supply only fixed names, counts, statuses and timings.
        print(json.dumps(dict(trace_id=state[1], event=name, **fields)), file=sys.stderr)
        return True
    return False


@contextmanager
def stage(name):
    start = time.monotonic()
    status = "error"
    try:
        check_time()
        yield
        check_time()
        status = "ok"
    finally:
        event(name, status=status, elapsed_ms=round((time.monotonic() - start) * 1000, 2))


def operation(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        state = _current.get()
        token = None
        if not state or state[0] is not self.runtime:
            # Indexing has a separate provider budget for each passage.
            end = math.inf if method.__name__ == "index" else time.monotonic() + self.runtime.deadline
            token = _current.set((self.runtime, uuid4().hex, end))
        try:
            with stage(method.__name__):
                return method(self, *args, **kwargs)
        finally:
            if token is not None:
                _current.reset(token)
    return run
