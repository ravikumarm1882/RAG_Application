"""Read-only API. Run uvicorn rag_training.api:create_app --factory."""

import asyncio
import json
import math
import os
import re
import time
from collections import deque
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .pipeline import RAGPipeline


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal["fallback", "dense", "hybrid", "bm25"] = "fallback"


class Source(BaseModel):
    id: str
    file: str
    start: int
    end: int


class Passage(Source):
    text: str
    section: str = ""


class Citation(Source):
    quote: str


class Claim(BaseModel):
    text: str
    citations: list[Citation]


class Answer(BaseModel):
    status: Literal["answered", "insufficient_evidence"]
    claims: list[Claim]


def configured_pipelines():
    load_dotenv(Path(".env"))
    key, tenants = os.getenv("RAG_API_KEY"), os.getenv("RAG_TENANTS")
    if bool(key) == bool(tenants):
        raise ValueError("Set exactly one of RAG_API_KEY or RAG_TENANTS.")
    if key:
        return {key: RAGPipeline()}
    mapping = json.loads(tenants)
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("RAG_TENANTS must map tenant names to unique API keys.")
    pipelines = {}
    root = Path(".rag/tenants").resolve()
    for name, secret in mapping.items():
        if (not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", name)
                or not isinstance(secret, str) or secret in pipelines):
            raise ValueError("Invalid tenant name or duplicate API key.")
        path = (root / name).resolve()
        if path.parent != root or path.name != name:
            raise ValueError("Invalid tenant index path.")
        pipelines[secret] = RAGPipeline(path)
    return pipelines


def create_app(pipelines=None, *, max_concurrent=4, per_minute=60):
    """Bind trusted server-side pipelines to bearer tokens at startup."""
    if pipelines is None:
        pipelines = configured_pipelines()
    if not pipelines or any(not re.fullmatch(r"[!-~]{32,256}", key) for key in pipelines):
        raise ValueError("Configure API keys of 32 to 256 non-space ASCII characters.")
    if len({p.index_path.resolve() for p in pipelines.values()}) != len(pipelines):
        raise ValueError("Each tenant requires a separate index.")
    if any(type(n) is not int or n < 1 for n in (max_concurrent, per_minute)):
        raise ValueError("API limits must be positive integers.")
    registry = {sha256(k.encode()).digest(): (p, deque()) for k, p in pipelines.items()}
    slots = asyncio.BoundedSemaphore(max_concurrent)
    admission = BoundedSemaphore(max_concurrent * 3)
    lock = Lock()
    bearer = HTTPBearer(auto_error=False)
    app = FastAPI(title="RAG Training", version=version("rag-training"))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"detail": "Invalid request. See /docs for the schema."}, status_code=422)

    @app.middleware("http")
    async def limit_body(request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Content-Length required."}, status_code=411)
            if len(length) > 6 or int(length) > 32768:
                return JSONResponse({"detail": "Request too large."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def authorize(auth: HTTPAuthorizationCredentials = Depends(bearer)):
        entry = registry.get(sha256(auth.credentials.encode()).digest()) if auth else None
        if not entry:
            raise HTTPException(401, "Invalid API key.", headers={"WWW-Authenticate": "Bearer"})
        pipeline, history = entry
        with lock:
            now = time.monotonic()
            while history and history[0] <= now - 60:
                history.popleft()
            if len(history) >= per_minute:
                wait = max(1, math.ceil(history[0] + 60 - now))
                raise HTTPException(429, "Rate limit exceeded.", headers={"Retry-After": str(wait)})
            history.append(now)
        return pipeline

    async def execute(fn, *args, **kwargs):
        busy = HTTPException(503, "Service busy.", headers={"Retry-After": "1"})
        if not admission.acquire(blocking=False):
            raise busy
        try:
            try:
                await asyncio.wait_for(slots.acquire(), timeout=0.5)
            except asyncio.TimeoutError:
                raise busy from None
            try:
                return await run_in_threadpool(fn, *args, **kwargs)
            except TimeoutError:
                raise HTTPException(504, "Query timed out.") from None
            except (RuntimeError, ValueError, OSError):
                raise HTTPException(503, "Index or provider unavailable.") from None
            finally:
                slots.release()
        finally:
            admission.release()

    home_page = Path(__file__).with_name("home.html").read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def home():
        return HTMLResponse(home_page, headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                                       "style-src 'unsafe-inline'; connect-src 'self'; "
                                       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
        })

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def ready(pipeline=Depends(authorize)):
        if not await execute(pipeline.store.ready):
            raise HTTPException(503, "Index unavailable.")
        return {"status": "ready"}

    @app.post("/v1/retrieve", response_model=list[Passage])
    async def retrieve(query: Query, pipeline=Depends(authorize)):
        return await execute(pipeline.retrieve, query.question, mode=query.mode)

    @app.post("/v1/ask", response_model=Answer)
    async def ask(query: Query, pipeline=Depends(authorize)):
        claims = await execute(pipeline.ask, query.question, mode=query.mode)
        return {"status": "answered" if claims else "insufficient_evidence", "claims": claims}

    return app
