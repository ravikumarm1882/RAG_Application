"""Document retrieval API. Run uvicorn rag_training.api:create_app --factory."""

import asyncio
import json
import math
import os
import re
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Query as QueryParam
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .document_crypto import DocumentKeyError, keys as document_keys
from . import answer_modes, preferences, routing, workspaces
from .conversations import Conversations
from .google_login import GoogleLogin, register_accounts, token
from .auth import COOKIE, LIFETIME, Sessions
from .grounding import confidence
from .pipeline import RAGPipeline
from .pages import page_with_appearance
from .runtime import answer_review, cancellation_scope
from .local_ai import InferenceBusy, privacy_mode
from .admin import register_admin
from .privacy import Privacy
from .usage import Usage, plans
from .library import register_library, upload_limits


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def access_mode():
    configured = bool(os.getenv("RAG_API_KEY") or os.getenv("RAG_TENANTS"))
    fallback = "production" if os.getenv("RAG_USERS") else "api" if configured else "development"
    mode = os.getenv("APP_ENV", fallback).strip().lower()
    enabled = os.getenv("AUTH_ENABLED", "").strip().lower()
    if mode not in ("development", "production", "api", "supabase") or enabled not in ("", "true", "false"):
        raise ValueError("Invalid APP_ENV or AUTH_ENABLED.")
    if mode == "supabase" and configured:
        raise ValueError("Supabase mode cannot share static API keys or tenant mappings.")
    if mode == "development" and (configured or enabled == "true"):
        mode = "api"
    if mode != "development" and enabled == "false":
        raise ValueError("Cannot disable authentication with production or API credentials.")
    if os.getenv("RAG_USERS") and mode != "production":
        raise ValueError("RAG_USERS requires APP_ENV=production.")
    return mode


def local_request(request):
    host = request.headers.get("host", "").lower()
    return (request.client is not None and request.client.host in ("127.0.0.1", "::1")
            and re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", host)
            and not any(k in request.headers for k in ("forwarded", "x-forwarded-for", "x-forwarded-host"))
            and request.headers.get("sec-fetch-site") not in ("cross-site", "same-site"))


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    files: list[str] | None = Field(default=None, min_length=1, max_length=250)
    mode: Literal["fallback", "dense", "hybrid", "bm25"] = "fallback"


class AnswerQuery(Query):
    local_model: str | None = Field(default=None, min_length=1, max_length=160)
    answer_mode: answer_modes.AnswerMode | None = None
    presentation: preferences.Presentation | None = None


class ChatQuery(AnswerQuery):
    temporary: bool = Field(default=False, strict=True)
    chat_id: UUID | None = None
    action: Literal["ask", "retrieve"]


class Source(BaseModel):
    id: str
    file: str
    start: int
    end: int
    page: int | None = None
    source_hash: str | None = None


class Passage(Source):
    text: str
    section: str = ""


class Citation(Source):
    quote_start: int | None = None
    quote_end: int | None = None
    quote: str


class Claim(BaseModel):
    text: str
    citations: list[Citation]


class Review(BaseModel):
    reason: str | None = None
    omitted: int | None = None


class Answer(BaseModel):
    review: Review | None = None
    passages: list[Passage] | None = None
    evidence_confidence: Literal["direct", "partial"] | None = None
    status: Literal["answered", "insufficient_evidence"]
    claims: list[Claim]


def configured_pipeline(*args, cloud_identity=None, **opts):
    from .vector_cloud import bind
    return bind(RAGPipeline(*args, **opts), cloud_identity)


def configured_pipelines():
    key, tenants = os.getenv("RAG_API_KEY"), os.getenv("RAG_TENANTS")
    if bool(key) == bool(tenants):
        raise ValueError("Set exactly one of RAG_API_KEY or RAG_TENANTS.")
    if key:
        return {key: configured_pipeline(strategy="auto")}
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
        pipelines[secret] = configured_pipeline(path, strategy="auto")
    return pipelines


ACCOUNT_ROOT = Path(".rag/accounts")


def create_app(pipelines=None, *, max_concurrent=4, per_minute=60):
    """Use loopback development by default. Injected key maps always require auth."""
    mode = "api"
    google = None
    sessions = None
    local = None
    injected = pipelines is not None
    if pipelines is None:
        load_dotenv(Path(".env"))
        from .vector_cloud import validate
        validate()
        document_keys()
        mode = access_mode()
        if mode == "supabase":
            google = GoogleLogin()
            pipelines = {}
        elif mode == "development":
            pipelines = {}
            local = (configured_pipeline(strategy="auto"), deque())
        else:
            pipelines = configured_pipelines()
    if (not pipelines and not local and not google) or any(not re.fullmatch(r"[!-~]{32,256}", key) for key in pipelines):
        raise ValueError("Configure API keys of 32 to 256 non-space ASCII characters.")
    if len({p.index_path.resolve() for p in pipelines.values()}) != len(pipelines):
        raise ValueError("Each tenant requires a separate index.")
    if any(type(n) is not int or n < 1 for n in (max_concurrent, per_minute)):
        raise ValueError("API limits must be positive integers.")
    registry = {sha256(k.encode()).digest(): (p, deque()) for k, p in pipelines.items()}
    if mode == "production":
        if not os.getenv("RAG_USERS"):
            raise ValueError("Configure RAG_USERS for production browser login.")
        tenants = {p.index_path.name if os.getenv("RAG_TENANTS") else "default": digest
                   for digest, (p, _) in registry.items()}
        from .session_audit import PasswordJournal
        sessions = Sessions(os.environ["RAG_USERS"], tenants)
        journal = PasswordJournal()
    slots = asyncio.BoundedSemaphore(max_concurrent)
    admission = BoundedSemaphore(max_concurrent * 3)
    lock = Lock()
    bearer = HTTPBearer(auto_error=False)

    async def password_expiry():
        while True:
            await asyncio.sleep(60)
            journal.sweep()

    @asynccontextmanager
    async def lifespan(app):
        if google:
            google.accounts.open_pool()
        workers = getattr(app.state, "workers", None)
        if workers:
            from .job_queue import setting
            await run_in_threadpool(workers.start, setting("INDEX_WORKERS", 2, 0 if google else 1, 16))
        watcher = None
        if google and app.state.monitor.enabled:
            watcher = asyncio.create_task(app.state.monitor.run(app, google.accounts, app.state.monitor_private))
        mailer = asyncio.create_task(notifications.run(google.accounts)) if google else None
        task = asyncio.create_task(privacy.schedule()) if privacy else None
        if sessions:
            task = asyncio.create_task(password_expiry())
        try:
            yield
        finally:
            if sessions:
                journal.sweep("shutdown")
                sessions.tokens.clear()
            try:
                if mailer:
                    mailer.cancel()
                    with suppress(asyncio.CancelledError):
                        await mailer
                if watcher:
                    watcher.cancel()
                    with suppress(asyncio.CancelledError):
                        await watcher
                if task:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
            finally:
                if workers:
                    await run_in_threadpool(workers.stop)
                if google:
                    await run_in_threadpool(google.accounts.close_pool)

    app = FastAPI(title="DocGems", version=version("rag-training"), lifespan=lifespan)

    limits = upload_limits() if local or google else None

    @app.exception_handler(DocumentKeyError)
    async def unavailable_documents(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"detail": "Invalid request. See /docs for the schema."}, status_code=422)

    @app.middleware("http")
    async def limit_body(request, call_next):
        if local and not local_request(request):
            return JSONResponse({"detail": "Development access is local only."}, status_code=403)
        if google and str(request.base_url).rstrip("/") != google.origin:
            return JSONResponse({"detail": "Invalid application origin."}, status_code=403)
        if google and request.method == "POST" and request.headers.get("origin") != google.origin:
            return JSONResponse({"detail": "Same-origin requests only."}, status_code=403)
        if sessions and request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS required."}, status_code=403)
        importing = google and request.url.path == "/v1/workspaces/import"
        uploading = limits is not None and (request.url.path == "/v1/documents/upload" or importing)
        if request.method == "POST" and (local or sessions or google):
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Same-origin requests only."}, status_code=403)
            expected = "multipart/form-data" if uploading else "application/json"
            if request.headers.get("content-type", "").split(";")[0].strip().lower() != expected:
                return JSONResponse({"detail": f"{expected} required."}, status_code=415)
            if uploading and request.headers.get("x-document-upload") != "1":
                return JSONResponse({"detail": "Missing upload header."}, status_code=403)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Content-Length required."}, status_code=411)
            # Allow bounded multipart headers in addition to the file payload.
            limit = limits["batch"] + 4096 * (limits["files"] + 1) if uploading else 32768
            if importing:
                limit += 1024**2
            if len(length) > len(str(limit)) or int(length) > limit:
                return JSONResponse({"detail": "Request too large."}, status_code=413)
        from .runtime import _operations
        monitor = app.state.monitor if google and request.url.path.startswith("/v1/") else None
        handle = _operations.set(monitor.times if monitor else None)
        started = time.monotonic()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            if hasattr(request.state, "timings"):
                request.state.timings.add(time.monotonic()-started)
        finally:
            _operations.reset(handle)
            if monitor:
                monitor.record(time.monotonic() - started, status)
            if google and hasattr(request.state, "library_uid"):
                privacy.leave(request.state.library_uid)
        if google:
            response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    def rate_limited(entry):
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

    personal = {}
    shared = {}
    team_locks = {}
    from .index_worker import Writer, enabled as queued
    def workspace_writer(path):
        return Writer(path) if queued() else Lock()
    privacy = Privacy(google.accounts, personal, app) if google else None
    plan = plans() if google else None

    async def personal_entry(request):
        epoch = privacy.epoch
        personalized = ai_mode == "private" and request.scope["route"].path in {
            "/v1/ask", "/v1/retrieve", "/v1/chats/send"}
        account = await run_in_threadpool(google.accounts.profile, token(request),
                                          include_preferences=personalized)
        uid = str(UUID(str(account["id"])))
        if request.headers.get("x-docgems-account", uid) != uid:
            raise HTTPException(401, "Account changed. Reload this page.")
        privacy.enter(request, uid, epoch)
        path = ACCOUNT_ROOT / uid
        if path.resolve() != ACCOUNT_ROOT.resolve() / uid or (path / "documents").resolve() != path.resolve() / "documents":
            raise HTTPException(503, "Personal storage unavailable.")
        key = workspaces.selected(request)
        if key.startswith("org-"):
            from .organizations import SharedUsage, authorize as authorize_org
            route = request.scope["route"].path
            if route.startswith("/v1/workspaces"):
                raise HTTPException(403, "Use personal workspace tools in your personal library.")
            write = request.method != "GET" and route.startswith("/v1/documents") and route != "/v1/documents/analyze"
            from .teams import actor
            actor.set(uid)
            config, budget, kind = await run_in_threadpool(authorize_org, google.accounts, uid, key, write, route,
                sha256(request.query_params["name"].encode()).hexdigest() if "name" in request.query_params else None)
            if personalized:
                request.state.preferences = preferences.effective(account["preferences"], key)
            # The server resolves storage from the validated membership, never a client path.
            base, _, child = key.partition(".")
            owner = ACCOUNT_ROOT / base
            if owner.resolve() != ACCOUNT_ROOT.resolve() / base:
                raise HTTPException(503, "Organization storage unavailable.")
            directory = workspaces.directory(owner, child or "default")
            if key not in shared:
                pipeline = configured_pipeline(directory, strategy="auto")
                pipeline.workspace_lock = team_locks.setdefault(base, workspace_writer(owner))
                pipeline.single_document = kind == "document"
                pipeline.workspace = key
                pipeline.owner = owner
                workspaces.configure(pipeline, config)
                pipeline.usage = SharedUsage(google.accounts, base[4:], plan("",budget))
                shared[key] = pipeline
            shared[key].usage.limits = plan("",budget)
            if uid not in personal:
                personal[uid] = ({}, deque(), workspace_writer(path))
            return shared[key], personal[uid][1]
        config = await run_in_threadpool(workspaces.settings, path, key)
        if personalized:
            request.state.preferences = preferences.effective(account["preferences"], key)
        if uid not in personal:
            personal[uid] = ({}, deque(), workspace_writer(path))
        spaces, history, writer = personal[uid]
        if key not in spaces:
            pipeline = configured_pipeline(workspaces.directory(path, key), strategy="auto")
            pipeline.workspace_lock = writer
            pipeline.workspace = key
            pipeline.owner = path
            workspaces.configure(pipeline, config)
            spaces[key] = pipeline
        pipeline = spaces[key]
        pipeline.usage = Usage(google.accounts, uid, plan(uid, account.get("quota_settings", {})))
        return pipeline, history

    async def job_access(request: Request):
        # Polling authenticates each time without spending the query budget.
        entry = local or await personal_entry(request)
        return entry[0]

    def timed(request, entry):
        from .diagnostics import Timings
        pipeline = entry[0]
        if not hasattr(pipeline,"timings"):
            pipeline.timings = Timings()
        request.state.timings = pipeline.timings
        return entry

    async def authorize(request: Request, auth: HTTPAuthorizationCredentials = Depends(bearer)):
        if google:
            return rate_limited(timed(request,await personal_entry(request)))
        digest = None
        if auth:
            digest = sha256(auth.credentials.encode()).digest()
        elif sessions and "authorization" not in request.headers:
            digest = sessions.resolve(request.cookies.get(COOKIE))
        if digest not in registry:
            raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})
        return rate_limited(registry[digest])

    async def development_access(request: Request):
        return rate_limited(timed(request,local))

    access = development_access if local else authorize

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
            except InferenceBusy:
                raise busy from None
            except (RuntimeError, ValueError, OSError):
                raise HTTPException(503, "Index or provider unavailable.") from None
            finally:
                slots.release()
        finally:
            admission.release()

    if google:
        from . import notifications
        notifications.configured()
        app.state.notification_accounts = google.accounts
        register_accounts(app, google)
    if local or google:
        root = Path(os.getenv("RAG_DOCS_DIR", "docs")) if local else None
        if queued():
            if google and not document_keys():
                raise ValueError("Hosted queue requires document encryption")
            from .index_worker import Workers
            app.state.workers = Workers(google.accounts if google else None,
                                        ACCOUNT_ROOT if google else root, local[0] if local else None)
        register_library(app, root, access, job_access, execute, limits)

    home_page = page_with_appearance("home.html")

    ai_mode = privacy_mode()
    home_page = home_page.replace('data-privacy="private"', f'data-privacy="{ai_mode}"')
    from .vector_cloud import CLOUD, backend
    if (not injected and backend() == CLOUD) or (injected and any(
            getattr(getattr(p, "store", None), "cloud", None) for p in pipelines.values())):
        home_page = home_page.replace('<body id="top"', '<body id="top" data-vector-cloud="true"')
        home_page = home_page.replace("Documents and search indexes stay on the application host.",
                                      "Documents and passage text stay on the host for search. Qdrant Cloud receives document and search vectors.")
        home_page = home_page.replace("Check the local index and Ollama.", "Check Qdrant Cloud and Ollama.")
    if ai_mode == "cloud":
        home_page = home_page.replace("Embeddings run locally.", "Indexing sends passages to Gemini.")
    if ai_mode != "private":
        home_page = home_page.replace("Your files stay private", "Original files stay on this computer")

    if sessions:
        def end_session(key, reason):
            entry = sessions.tokens.pop(key, None)
            if entry:
                journal.sweep(reason, entry[3])

        @app.post("/auth/login")
        async def login(credentials: Login, request: Request, response: Response):
            if not sessions.allow_login(request.client.host if request.client else "unknown"):
                journal.login(credentials.username, request, "rate_limited")
                raise HTTPException(429, "Too many login attempts.", headers={"Retry-After": "60"})
            tenant = await execute(sessions.verify, credentials.username, credentials.password)
            if tenant is None:
                journal.login(credentials.username, request, "invalid_credentials")
                raise HTTPException(401, "Invalid username or password.")
            end_session(request.cookies.get(COOKIE), "replaced")
            if len(sessions.tokens) >= 4096:
                end_session(next(iter(sessions.tokens)), "session_limit")
            key = sessions.issue(tenant, credentials.username)
            journal.login(credentials.username, request, "", sessions.tokens[key][3], LIFETIME)
            response.set_cookie(COOKIE, key, max_age=LIFETIME,
                                secure=True, httponly=True, samesite="strict", path="/")
            return {"signed_in": True}

        def browser_session(request):
            key = request.cookies.get(COOKIE)
            if sessions.resolve(key) is None:
                raise HTTPException(401, "Sign in again.")
            entry = sessions.tokens[key]
            if request.headers.get("x-docgems-session", entry[3]) != entry[3]:
                raise HTTPException(409, "Session changed. Reload before signing out.")
            return entry

        @app.get("/auth/history")
        async def local_history(request: Request, offset: int = QueryParam(0, ge=0)):
            return journal.history(browser_session(request)[2], offset)

        @app.get("/auth/session")
        async def session_info(request: Request):
            _, expiry, username, sid = browser_session(request)
            return dict(display_name=username, role="user", session_id=sid, sign_in_alert=journal.alert(username),
                        expires_in=max(0, int(expiry - time.monotonic())))

        @app.post("/auth/logout-all")
        async def logout_all(request: Request, response: Response):
            _, _, username, sid = browser_session(request)
            if request.headers.get("x-docgems-session") != sid:
                raise HTTPException(409, "Reload before signing out.")
            for key, entry in list(sessions.tokens.items()):
                if entry[2] == username:
                    end_session(key, "logout_all")
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
            return {"signed_in": False}

        @app.post("/auth/logout")
        async def logout(request: Request, response: Response):
            if "x-docgems-session" in request.headers:
                browser_session(request)
            end_session(request.cookies.get(COOKIE), "logout")
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
            return {"signed_in": False}

    from .pages import workspace_page
    public_page = workspace_page(home_page, "/")
    application_page = workspace_page(home_page, "/dashboard")

    @app.get("/login", include_in_schema=False)
    @app.get("/organizations", include_in_schema=False)
    @app.get("/dashboard", include_in_schema=False)
    @app.get("/documents", include_in_schema=False)
    @app.get("/documents/upload", include_in_schema=False)
    @app.get("/documents/{document}", include_in_schema=False)
    @app.get("/chat", include_in_schema=False)
    @app.get("/chat/history", include_in_schema=False)
    @app.get("/chat/{conversation}", include_in_schema=False)
    @app.get("/profile", include_in_schema=False)
    @app.get("/preferences", include_in_schema=False)
    @app.get("/settings", include_in_schema=False)
    @app.get("/403", include_in_schema=False)
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def home(request: Request):
        signed_in = bool(sessions and sessions.resolve(request.cookies.get(COOKIE)))
        path = request.url.path
        session_data = None
        if google and request.cookies.get(COOKIE):
            try:
                session_data = await run_in_threadpool(google.accounts.session_info, request.cookies[COOKIE], page=True)
                signed_in = True
            except HTTPException as exc:
                if exc.status_code not in (401, 403):
                    raise
        if path not in ("/", "/login", "/403") and (google or sessions) and not signed_in:
            from urllib.parse import quote
            return RedirectResponse("/login?next=" + quote(path, safe=""), status_code=303)
        template = public_page if path in ("/", "/login") else application_page
        page = template.replace('data-mode="development"', f'data-mode="{mode}"')
        if signed_in:
            page = page.replace('data-session="no"', 'data-session="yes"')
        if session_data:
            # This is the same non-credential identity available via /auth/session.
            from html import escape
            import json
            initial = escape(json.dumps(session_data, default=str), quote=True)
            page = page.replace("<body ", f'<body data-identity="{initial}" ', 1)
        return HTMLResponse(page, status_code=403 if path == "/403" else 200, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                                       "style-src 'unsafe-inline'; img-src data:; connect-src 'self'; "
                                       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
        })

    if google or local:
        @app.get("/v1/diagnostics")
        async def diagnostics(pipeline=Depends(access)):
            from .diagnostics import check
            return await run_in_threadpool(check, pipeline, google.accounts if google else None, ai_mode=="private")

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def ready(pipeline=Depends(access)):
        if not await execute(pipeline.store.ready):
            raise HTTPException(503, "Index unavailable.")
        return {"status": "ready"}

    async def query_user(request, pipeline, fn, query):
        settings = getattr(request.state, "preferences", None)
        if "mode" not in query.model_fields_set:
            if settings and settings.search != "auto":
                query = query.model_copy(update={"mode": settings.search})
            elif ai_mode == "private" and isinstance(query, AnswerQuery) and getattr(query, "action", "ask") == "ask":
                query = query.model_copy(update={"mode": "hybrid"})
        async def watch_disconnect(flag):
            while True:
                await asyncio.sleep(0.15)
                if await request.is_disconnected():
                    flag.set()
                    return

        with cancellation_scope() as flag:
            watcher = asyncio.create_task(watch_disconnect(flag))
            try:
                result = await run_query(pipeline, fn, query)
                if flag.is_set():
                    raise HTTPException(499, "Stopped.")
                return result
            finally:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher

    async def run_query(pipeline, fn, query):
        options = {"mode": query.mode}
        if query.files is not None:
            options["files"] = query.files
        if google:
            return await execute(pipeline.usage.run, fn, query.question, question=True, **options)
        return await execute(fn, query.question, **options)

    @app.post("/v1/retrieve", response_model=list[Passage], response_model_exclude_none=True)
    async def retrieve(request: Request, query: Query, pipeline=Depends(access)):
        return await query_user(request, pipeline, pipeline.retrieve, query)

    if google and ai_mode == "private":
        @app.get("/v1/models")
        async def available_models(pipeline=Depends(job_access)):
            return {"models": await execute(routing.choices)}

    @app.post("/v1/ask", response_model=Answer, response_model_exclude_none=True)
    async def ask(request: Request, query: AnswerQuery, pipeline=Depends(access)):
        with answer_review() as review:
            result = await run_answer(request, query, pipeline)
        if ai_mode == "private" and pipeline.strategy == "auto" and review:
            result["review"] = review
        return result

    async def run_answer(request, query, pipeline):
        if ai_mode == "private":
            saved = getattr(request.state, "preferences", None) or preferences.Preferences()
            if query.presentation is not None:
                saved = saved.model_copy(update=query.presentation.model_dump(exclude_unset=True))
            profile = query.answer_mode or saved.answer_mode
            pipeline = preferences.resolve(pipeline, saved)
            request.state.replay = dict(
                files=query.files, answer_mode=profile,
                mode=query.mode if "mode" in query.model_fields_set else (
                    saved.search if saved.search != "auto" else "hybrid"),
                presentation=saved.model_dump(include=set(preferences.Presentation.model_fields)))
            pipeline = answer_modes.configure(pipeline, profile, query.question,
                                              automatic_length=saved.length == "auto")
            if isinstance(query, ChatQuery):
                pipeline.answer_sources = []
            if query.local_model and query.local_model not in await execute(routing.choices):
                raise HTTPException(422, "Choose an available approved local model.")
            task = routing.classify(profile, query.question, saved.language)
            with routing.using(task, query.local_model):
                claims = await query_user(request, pipeline, pipeline.ask, query)
        else:
            if query.local_model or query.answer_mode or query.presentation is not None:
                raise HTTPException(422, "Answer modes require Private AI.")
            claims = await query_user(request, pipeline, pipeline.ask, query)
        if not claims:
            result = {"status": "insufficient_evidence", "claims": []}
            if ai_mode == "private" and isinstance(query, ChatQuery) and pipeline.answer_sources:
                limit = 6 if query.files and 2 <= len(query.files) <= 6 and answer_modes.COMPARISON.search(query.question) else 3
                result["passages"] = pipeline.answer_sources[:limit]
            return result
        return {"status": "answered", "claims": claims, "evidence_confidence": confidence(claims)}

    if google:
        from . import organizations
        privacy.register(ACCOUNT_ROOT)
        notifications.register(app, privacy)
        organizations.register(app, privacy)
        if ai_mode == "private":
            preferences.register(privacy, ACCOUNT_ROOT)
        register_admin(app, google.accounts, plan, ACCOUNT_ROOT, privacy, private=ai_mode == "private")
        workspaces.register(app, access, job_access, execute, limits,
                            lambda path, **opts: configured_pipeline(path, **opts))
        chats = Conversations(google.accounts, ACCOUNT_ROOT)
        chats.register(app)

        @app.post("/v1/chats/send")
        async def send(request: Request, query: ChatQuery, pipeline=Depends(access)):
            if (query.local_model is not None or query.answer_mode is not None or query.presentation is not None) and query.action != "ask":
                raise HTTPException(422, "Answer modes apply only to answers.")
            if query.chat_id:
                await run_in_threadpool(chats.check, request, query.chat_id)
            if query.action == "ask":
                result = Answer.model_validate(await ask(request, query, pipeline)).model_dump(exclude_none=True)
                if hasattr(request.state, "replay"):
                    result["replay"] = request.state.replay
            else:
                result = [Passage.model_validate(item).model_dump(exclude_none=True)
                          for item in await retrieve(request, query, pipeline)]
            if await request.is_disconnected():
                raise HTTPException(499, "Stopped.")
            chat_id, turn_id = await run_in_threadpool(chats.save, request, query, result)
            return {"chat_id": chat_id, "turn_id": turn_id, "response": result,
                    **({"temporary": True} if getattr(request.state, "temporary", False) else {})}

    @app.exception_handler(404)
    async def not_found(request: Request, error):
        from fastapi.exception_handlers import http_exception_handler
        if request.scope.get("route") is None and "text/html" in request.headers.get("accept", ""):
            from .pages import error_page
            return error_page(404)
        return await http_exception_handler(request, error)

    return app
