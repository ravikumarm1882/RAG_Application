"""Private AI model inventory and single-server administrator policy."""
import json
import os
import re
import time
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPConnection, HTTPException as ProtocolError
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field

from . import local_ai, routing as routes

POLICY = Path(".rag/model-policy.json")
_LOCK = Lock()
_NAME = re.compile(r"[a-zA-Z0-9_.:-]{1,160}")


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    approved: dict[str, str] = Field(max_length=64)
    routing: routes.Routing = Field(default_factory=routes.Routing)
    generation: str
    vision: str
    embedding: str
    revision: int = Field(ge=0)


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str = Field(max_length=160)


def policy():
    try:
        data = POLICY.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RuntimeError("Cannot read the local model policy.") from exc
    try:
        return Policy.model_validate_json(data)
    except ValueError as exc:
        raise RuntimeError("Invalid model policy. Restore the server backup.") from exc


def port():
    url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([0-9]{1,5})", url)
    if not match or not 0 < int(match[1]) <= 65535:
        raise ValueError("Ollama must use a loopback HTTP endpoint.")
    return int(match[1])


def local(name):
    return isinstance(name, str) and bool(_NAME.fullmatch(name)) and "cloud" not in name.lower()


def call(path, payload=None, timeout=3):
    conn = HTTPConnection("127.0.0.1", port(), timeout=timeout)
    try:
        conn.request("POST" if payload else "GET", path, json.dumps(payload) if payload else None,
                     {"Content-Type": "application/json"})
        result = conn.getresponse()
        if result.status != 200:
            raise RuntimeError("Ollama request failed. Check the model and service.")
        data = json.loads(result.read(2**21))
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError
        return data
    except (ProtocolError, ValueError, OSError) as exc:
        raise RuntimeError("Check the local Ollama service and retry.") from exc
    finally:
        conn.close()


def tags():
    rows = call("/api/tags").get("models")
    if not isinstance(rows, list):
        raise RuntimeError("Invalid Ollama model inventory.")
    return {row["name"]: row for row in rows if isinstance(row, dict) and local(row.get("name"))
            and not row.get("remote_model") and not row.get("remote_host")
            and isinstance(row.get("digest"), str) and row["digest"]}


def capabilities(name):
    info = call("/api/show", {"model": name})
    if info.get("remote_model") or info.get("remote_host"):
        return []
    caps = info.get("capabilities")
    return [c for c in ("completion", "vision", "embedding", "tools", "thinking")
            if isinstance(caps, list) and c in caps]


def environment_model(vision=False):
    return os.getenv("OLLAMA_VISION_MODEL", "").strip() if vision else os.getenv("OLLAMA_MODEL", "qwen2.5:3b")


def configured(vision=False):
    p = policy()
    return (p.vision if vision else p.generation) if p else environment_model(vision)


def inference_model(vision=False):
    p = policy()
    if not p:
        return environment_model(vision)
    name = p.vision if vision else p.generation
    if not name or not local(name) or not p.approved.get(name):
        raise RuntimeError("No approved local model. Ask a super admin to select one.")
    if tags().get(name, {}).get("digest") != p.approved[name]:
        raise RuntimeError("Local model changed or missing. Review approvals in Local models.")
    return name


@lru_cache(maxsize=1)
def _active_embedding(path):
    p = policy()
    return p.embedding if p else local_ai.environment_embedding()


def embedding():
    if os.getenv("PRIVACY_MODE", "private").strip().lower() != "private":
        return local_ai.environment_embedding()
    if not POLICY.exists() and not _active_embedding.cache_info().currsize:
        return local_ai.environment_embedding()
    return _active_embedding(POLICY.resolve())


def installed(name):
    return name in local_ai.MODELS and all(path.is_file() for path, _, _ in local_ai.artifacts(name))


def inventory():
    p = policy()
    active = embedding()
    approved = p.approved if p else {}
    rows = {}
    error = ""
    try:
        rows = tags()
    except (ValueError, RuntimeError) as exc:
        error = str(exc)
    models = []
    deadline = time.monotonic() + 6
    for name, row in sorted(rows.items(), key=lambda pair: pair[0] not in approved):
        caps = []
        if time.monotonic() < deadline:
            try:
                caps = capabilities(name)
            except RuntimeError:
                pass
        models.append(dict(name=name, digest=row["digest"], size=row.get("size"),
                           capabilities=caps, approved=approved.get(name) == row["digest"]))
    for name in approved.keys() - rows.keys():
        models.append(dict(name=name, digest="", size=None, capabilities=[], approved=False))
    return dict(routing=p.routing.model_dump() if p else routes.Routing().model_dump(),
                resources=routes.resources(), models=models, error=error, revision=p.revision if p else 0,
                generation=configured(), vision=configured(True), active_embedding=active,
                embedding=p.embedding if p else active,
                embeddings={key: installed(key) for key in local_ai.MODELS})


def save(change):
    from fastapi import HTTPException

    with _LOCK:
        previous = policy()
        if change.revision != (previous.revision if previous else 0):
            raise HTTPException(409, "Model settings changed. Refresh the dashboard.")
        active = _active_embedding(POLICY.resolve())
        if change.embedding not in local_ai.MODELS:
            raise HTTPException(422, "Unsupported embedding model.")
        if change.embedding != active:
            if not installed(change.embedding):
                raise HTTPException(422, "Install the selected embedding model first.")
            with local_ai._LOAD:
                local_ai._load(change.embedding)
        if any(name and name not in change.approved for name in (change.generation, change.vision)):
            raise HTTPException(422, "Choose approved models or disable the feature.")
        if change.routing.enabled and not change.generation:
            raise HTTPException(422, "Select an answer model before enabling routing.")
        if any(name not in change.approved for name in change.routing.preferred.values()):
            raise HTTPException(422, "Choose approved routing preferences.")
        rows = tags() if change.approved else {}
        for name, digest in change.approved.items():
            if not local(name) or not digest or rows.get(name, {}).get("digest") != digest:
                raise HTTPException(409, "Model missing or replaced. Refresh and review approvals.")
            caps = capabilities(name)
            if "completion" not in caps or (name == change.vision and "vision" not in caps):
                raise HTTPException(422, "Check model capabilities and vision support.")
        change.revision += 1
        POLICY.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=POLICY.parent, delete=False) as out:
            temp = Path(out.name)
            out.write(change.model_dump_json().encode())
        try:
            temp.replace(POLICY)
        finally:
            temp.unlink(missing_ok=True)
        return {"revision": change.revision}


def register(app, privacy, authorize):
    from fastapi import HTTPException, Request

    def elevated(request):
        with privacy.scope(request, recent=True) as (_, _, actor):
            if actor["role"] != "super_admin":
                raise HTTPException(403, "Super admin required.")

    @app.get("/admin/models")
    def list_models(request: Request):
        with privacy.accounts.connection() as db:
            authorize(db, request)
        return inventory()

    @app.post("/admin/models")
    def update_models(request: Request, change: Policy):
        elevated(request)
        try:
            return save(change)
        except (ValueError, RuntimeError, OSError) as exc:
            raise HTTPException(503, "Cannot save. Check Ollama, embedding files and server storage.") from exc

    @app.post("/admin/models/test")
    def test_model(request: Request, probe: Probe):
        elevated(request)
        name = probe.model
        try:
            if not local(name) or name not in tags() or "completion" not in capabilities(name):
                raise HTTPException(422, "Choose an installed local completion model.")
            start = time.monotonic()
            response = call("/api/chat", {"model": name, "stream": False, "think": False,
                            "messages": [{"role": "user", "content": "Reply with OK."}],
                            "options": {"num_predict": 16, "temperature": 0}}, timeout=45)
            message = response.get("message")
            if not isinstance(message, dict) or not str(message.get("content") or "").strip():
                raise RuntimeError
            return {"elapsed_ms": round((time.monotonic() - start) * 1000)}
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(503, "No usable response. Check Ollama and available memory.") from exc
