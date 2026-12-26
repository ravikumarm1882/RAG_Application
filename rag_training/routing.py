"""Request-scoped selection for local text inference."""
import os
import re
import subprocess
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .answer_modes import COMPARISON

Task = Literal["quick", "balanced", "deep", "summary", "compare", "multilingual"]
GIB = 1024 ** 3
_request = ContextVar("local_route", default=None)


class NoModelCapacity(RuntimeError):
    """No approved local model fits the available memory."""


class Routing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    fallback: bool = True
    allow_selection: bool = False
    preferred: dict[Task, str] = {}


def classify(mode, question, language):
    if language not in ("auto", "English", "Source language") or re.search(
            r"[^\W\d_a-zA-Z]|\btranslate\b", question, re.I):
        return "multilingual"
    if COMPARISON.search(question):
        return "compare"
    if re.search(r"\b(summari[sz]e|summary|overview)\b", question, re.I):
        return "summary"
    if mode == "balanced":
        if len(question) > 240 or question.count("?") > 1:
            return "deep"
        if len(question) < 90 and re.match(r"^(who|when|where|how many|what is)\b", question, re.I):
            return "quick"
    return mode


@contextmanager
def using(task, selection=None):
    token = _request.set((task, selection))
    try:
        yield
    finally:
        _request.reset(token)


@lru_cache(maxsize=2)
def _gpu_free(interval):
    executable = (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/nvidia-smi.exe"
                  if os.name == "nt" else Path("/usr/bin/nvidia-smi"))
    try:
        if executable.is_file():
            result = subprocess.check_output(
                [str(executable), "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                timeout=0.8, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return max(map(int, result.splitlines())) * 1024 ** 2
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def resources():
    ram = None
    try:
        if os.name == "nt":
            import ctypes
            # MEMORYSTATUSEX starts with two DWORDs followed by seven DWORDLONGs.
            status = (ctypes.c_uint64 * 8)()
            status[0] = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                ram = status[2]
        else:
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    ram = int(line.split()[1]) * 1024
                    break
    except (OSError, ValueError, IndexError, AttributeError):
        pass
    return dict(cores=os.cpu_count() or 1, ram=ram, vram=_gpu_free(int(time.monotonic() // 10)))


def eligible(policy, rows):
    from .model_management import local
    return sorted(name for name, digest in policy.approved.items()
                  if local(name) and digest and rows.get(name, {}).get("digest") == digest)


def choices():
    from .model_management import policy, tags
    p = policy()
    if p and p.generation and p.routing.enabled and p.routing.allow_selection:
        return eligible(p, tags())
    return []


def rank(p, rows, task, hardware, resident=()):
    """Prefer configured models within estimated capacity, then task fit."""
    ram, gpu = hardware["ram"], hardware["vram"]
    preferred = p.routing.preferred.get(task)
    scored = []
    for name in eligible(p, rows):
        size = rows[name].get("size")
        known = type(size) is int and size > 0
        footprint = size + GIB if known else 0
        accelerated = bool(known and gpu and footprint <= gpu)
        if known and ram is not None and footprint > ram and not accelerated and name not in resident:
            continue
        small = task == "quick" or (task == "balanced" and hardware["cores"] <= 4 and not gpu)
        weight = footprint if small else -footprint
        scored.append(((name != preferred, not known, not accelerated,
                        task == "balanced" and not small and name != p.generation,
                        weight, name != p.generation, name), name))
    return [name for _, name in sorted(scored)]


def for_question(question, mode):
    if _request.get() is not None:
        return nullcontext()
    return using(classify(mode or "balanced", question, "auto"))


def candidates():
    from .model_management import call, inference_model, policy, tags
    request = _request.get()
    p = policy() if request else None
    if not p or not p.routing.enabled or not p.generation:
        if request and request[1]:
            raise RuntimeError("Model selection unavailable.")
        yield inference_model()
        return
    task, selected = request
    rows = tags()
    if selected:
        if not p.routing.allow_selection or selected not in eligible(p, rows):
            raise RuntimeError("Selected model unavailable.")
        yield selected
        return
    try:
        loaded = call("/api/ps", timeout=1).get("models")
    except (RuntimeError, OSError, ValueError):
        loaded = None
    resident = set()
    for row in loaded if isinstance(loaded, list) else ():
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            name = row["name"]
            if name in p.approved and row.get("digest") == p.approved[name]:
                resident.add(name)
    names = rank(p, rows, task, resources(), resident)
    if not names:
        raise NoModelCapacity("No approved local model fits available resources.")
    yield names[0]
    if p.routing.fallback and len(names) > 1 and policy() == p and names[1] in eligible(p, tags()):
        yield names[1]
