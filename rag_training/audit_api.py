"""Read-only alias-based event queries and restricted, audited account lookup."""
from datetime import date, datetime, timezone, timedelta
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Query, Request

from .accounts import audit, digest
from .google_login import token
from .session_audit import download


def filters(start: date | None = None, end: date | None = None, alias: UUID | None = None,
            event: str = Query("", max_length=256), outcome: Literal["allowed", "denied", ""] = "",
            alerts: bool = False):
    if start and end and start > end:
        raise HTTPException(422, "Choose an end date on or after the start date.")
    where, params = ["pseudonymized"], []
    for value, field in ((start, "occurred_at >= %s"), (end, "occurred_at < %s")):
        if value:
            stamp = datetime.combine(value, datetime.min.time(), timezone.utc)
            if field.endswith("< %s"):
                if value == date.max:
                    continue
                stamp += timedelta(days=1)
            where.append(field)
            params.append(stamp)
    if alias:
        where.append("(actor=%s OR target=%s)")
        params.extend([alias, alias])
    if event:
        where.append("action=%s")
        params.append(event)
    if outcome:
        where.append("outcome=%s")
        params.append(outcome)
    if alerts:
        where.append("details ? 'alert'")
    return " AND ".join(where), params


def register(app, privacy, authorize):
    def rows(db, query, offset, limit):
        condition, params = query
        return db.execute("SELECT id,occurred_at,actor,target,action,outcome,details "
                          "FROM docgems.audit_logs WHERE " + condition +
                          " ORDER BY id DESC LIMIT %s OFFSET %s", (*params, limit, offset)).fetchall()

    @app.get("/admin/audit")
    def history(request: Request, offset: int = Query(0, ge=0), query=Depends(filters)):
        with privacy.accounts.connection() as db:
            authorize(db, request)
            return rows(db, query, offset, 50)

    @app.post("/admin/audit/export")
    def export(request: Request, kind: Literal["csv", "xlsx"], query=Depends(filters)):
        with privacy.scope(request, recent=True) as (db, uid, actor):
            if actor["role"] not in ("admin", "super_admin"):
                raise HTTPException(403, "Admin required.")
            result = rows(db, query, 0, 10001)
            if len(result) > 10000:
                raise HTTPException(413, "Narrow the filters to 10,000 events or fewer.")
            audit(db, uid, uid, "audit_export_" + kind)
        return download(result, kind)

    @app.post("/admin/audit/identity/{alias}")
    def identify(request: Request, alias: UUID):
        with privacy.scope(request, recent=True) as (db, uid, actor):
            allowed = actor["role"] == "super_admin"
            user = db.execute("SELECT id,protected,display_name,email FROM docgems.profiles "
                              "WHERE audit_alias=%s", (alias,)).fetchone() if allowed else None
            audit(db, uid, user["id"] if user else uid, "audit_identity", bool(user))
            if user:
                privacy.accounts.crypto.profile(user)
                return dict(display_name=user["display_name"], email=user["email"])
        if not allowed:
            raise HTTPException(403, "Super admin required.")
        raise HTTPException(404, "No current profile for this alias.")

    @app.get("/auth/history")
    def personal(request: Request, offset: int = Query(0, ge=0)):
        with privacy.scope(request) as (db, uid, _):
            if "x-docgems-session" in request.headers:
                if not db.execute("SELECT 1 FROM docgems.sessions WHERE digest=%s AND session_id::text=%s",
                                  (digest(token(request)), request.headers["x-docgems-session"])).fetchone():
                    raise HTTPException(409, "Session changed.")
            return db.execute("SELECT occurred_at,action,outcome,details FROM docgems.audit_logs "
                              "WHERE pseudonymized AND target=(SELECT audit_alias FROM docgems.profiles WHERE id=%s) "
                              "AND action IN ('login','logout','logout_all','session_revoked','session_expired') "
                              "ORDER BY occurred_at DESC,id DESC LIMIT 50 OFFSET %s", (uid, offset)).fetchall()
