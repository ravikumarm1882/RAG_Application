"""Administrative metadata only. Never return file paths, chat text or vectors."""
from pathlib import Path
from shutil import disk_usage
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from .google_login import token
from .accounts import audit
from .pages import page_with_appearance
from .preferences import read as read_preferences
from .workspaces import collection, directory as workspace_dir, totals
from .usage import Usage

Limit = Annotated[int, Field(strict=True, ge=1, le=1000000000)]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Literal["free", "premium"] | None = None
    storage_mb: Limit | None = None
    documents: Limit | None = None
    daily: Limit | None = None
    monthly: Limit | None = None


def register_admin(app, accounts, plan, root, privacy, *, private=False):
    page = page_with_appearance("admin.html")

    def authorize(db, request):
        actor = accounts.current(db, token(request))
        if actor["role"] not in ("admin", "super_admin"):
            raise HTTPException(403, "Administrator required.")
        return actor

    from . import audit_api, operations
    operations.register(app, accounts, privacy, authorize, root, private)
    audit_api.register(app, privacy, authorize)
    if private:
        from .model_management import register
        register(app, privacy, authorize)

    @app.get("/admin/privacy")
    def privacy_overview(request: Request, offset: int = Query(0, ge=0)):
        with accounts.connection() as db:
            if authorize(db, request)["role"] != "super_admin":
                raise HTTPException(403, "Super admin required.")
            preferences = db.execute("""
                SELECT count(*) FILTER (WHERE history_enabled) AS saving,
                       count(*) FILTER (WHERE retention_days>0) AS automatic,
                       count(*) FILTER (WHERE retention_days=0) AS indefinite
                FROM docgems.profiles
            """).fetchone()
            counts = db.execute("""
                SELECT count(*) FILTER (WHERE email_digest IS NOT NULL) AS pending,
                       count(*) FILTER (WHERE email_digest IS NULL) AS completed,
                       count(*) FILTER (WHERE NOT files_done) AS files_pending,
                       count(*) FILTER (WHERE NOT auth_done) AS auth_pending,
                       count(*) FILTER (WHERE email_digest IS NOT NULL AND
                                        requested_at < now()-interval '24 hours') AS overdue
                FROM docgems.account_deletions
            """).fetchone()
            jobs = db.execute("""
                SELECT job_id, requested_at, last_attempt_at, attempts, files_done, auth_done
                FROM docgems.account_deletions WHERE email_digest IS NOT NULL
                ORDER BY requested_at, job_id LIMIT 50 OFFSET %s
            """, (offset,)).fetchall()
        return dict(**preferences, **counts, jobs=jobs, sweep=privacy.last_sweep,
                    auth_configured=bool(accounts.delete_identity), database_encrypted=bool(accounts.crypto.ring))

    @app.post("/admin/privacy/cleanup/{job_id}/retry")
    def retry_cleanup(request: Request, job_id: UUID):
        # The worker only accepts an existing committed deletion. Never take a user ID from this route.
        with privacy.scope(request, recent=True) as (db, uid, actor):
            if actor["role"] != "super_admin":
                raise HTTPException(403, "Super admin required.")
            job = db.execute("SELECT user_id FROM docgems.account_deletions "
                             "WHERE job_id=%s AND email_digest IS NOT NULL", (job_id,)).fetchone()
            if not job:
                raise HTTPException(404, "No pending deletion for this job.")
            audit(db, uid, uid, "retry_account_cleanup")
        # Release the caller's session lock before network and filesystem operations.
        return {"cleanup_pending": not privacy.cleanup(job["user_id"])}

    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    def portal(request: Request):
        try:
            with accounts.connection() as db:
                authorize(db, request)
        except HTTPException as error:
            if "text/html" not in request.headers.get("accept", ""):
                raise
            if error.status_code == 401:
                from fastapi.responses import RedirectResponse
                return RedirectResponse("/login?next=/admin", status_code=303)
            if error.status_code == 403:
                from .pages import error_page
                return error_page(403)
            raise
        return HTMLResponse(page, headers={"Cache-Control": "no-store", "Content-Security-Policy":
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})

    @app.get("/admin/overview")
    def overview(request: Request):
        with accounts.connection() as db:
            actor = authorize(db, request)
            display = None
            if private:
                db.execute("SELECT set_config('docgems.account',%s,true)", (str(actor["id"]),))
                settings, version = read_preferences(db, actor["id"], accounts.crypto)
                display = dict(appearance=settings.appearance, version=version)
            alerts = db.execute("SELECT count(*) AS n FROM docgems.audit_logs WHERE details ? 'alert' "
                                "AND occurred_at >= now()-interval '24 hours'").fetchone()["n"]
            counts = db.execute("SELECT count(*) AS total, count(*) FILTER (WHERE active) AS active "
                                "FROM docgems.profiles").fetchone()
        jobs = [lib.latest.copy() for lib in app.state.libraries.copy().values()]
        return dict(**counts, alerts=alerts, audit_days=accounts.audit_days, audit_ip=accounts.audit_ip, actor=actor["id"], role=actor["role"], display=display, local_models=private,
                    running=sum(j.get("state") == "running" for j in jobs),
                    failed=sum(j.get("state") == "failed" for j in jobs),
                    free_bytes=disk_usage(root if root.exists() else Path.cwd()).free)

    @app.get("/admin/users/{uid}/usage")
    def metrics(request: Request, uid: UUID):
        with accounts.connection() as db:
            authorize(db, request)
            row = db.execute("SELECT quota_settings FROM docgems.profiles WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise HTTPException(404, "Unknown user.")
        path = root / str(uid)
        directory = path / "documents"
        if path.resolve() != root.resolve() / str(uid) or directory.resolve() != path.resolve() / "documents":
            raise HTTPException(503, "Storage unavailable.")
        libraries = [lib for pipeline, lib in app.state.libraries.copy().items() if pipeline.owner == path]
        library = next((lib for lib in libraries if lib.latest.get("state") == "running"),
                       libraries[0] if libraries else None)
        job = library.latest.copy() if library else {}
        counts = {}
        if library and not library.writer.acquire(blocking=False):
            state = "Busy"
        else:
            try:
                counts = totals(path)
                published = any((workspace_dir(path, k) / "active.json").is_file() for k in collection(path))
                state = "Published" if published else "No index"
            except OSError:
                state = "Storage unavailable"
            finally:
                if library:
                    library.writer.release()
        if job.get("state") == "running":
            state = f"Indexing {job['percent']}%"
        elif job.get("state") == "failed":
            state += " (last job failed)"
        meter = Usage(accounts, str(uid), plan(str(uid), row["quota_settings"]))
        return dict(index=state, **meter.dashboard(counts))

    @app.post("/admin/users/{uid}/limits")
    def update(request: Request, uid: UUID, change: Settings):
        return accounts.manage(token(request), uid, settings=change.model_dump(exclude_none=True))
