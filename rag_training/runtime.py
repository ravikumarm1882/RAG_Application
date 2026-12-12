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


_current = ContextVar("rag_operation", default=None)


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


def circuit(provider):
    state = _current.get()
    return state[0].circuits.get(provider) if state else None


def remaining():
    state = _current.get()
    return state[2] - time.monotonic() if state else math.inf


def check_time():
    if remaining() <= 0:
        raise TimeoutError("Query deadline exceeded.")


def event(name, **fields):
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
