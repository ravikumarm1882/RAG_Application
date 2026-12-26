"""Authenticated self-service controls for the single-worker DocGems server."""
import asyncio
import hashlib
import json
import logging
import shutil
from datetime import datetime, timezone
from collections import Counter
from contextlib import contextmanager
from tempfile import TemporaryFile
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .document_crypto import export_file
from .accounts import audit, digest
from .auth import COOKIE
from . import preferences
from .conversations import EXPIRED, expire
from .google_login import token
from .library import sources
from .workspaces import collection, directory as workspace_dir
from .catalog import labels, versions

POLICY = "1.12"


class RetentionRule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    retention_days: int = Field(ge=0, le=3650)


class Preferences(RetentionRule):
    history_enabled: bool
    acknowledge: bool
    preview_id: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


def retention_preview(db, uid, current, days):
    # Bind confirmation to the exact account, policy and set of affected chats.
    signature = hashlib.sha256(f"{uid}:{current}:{days}".encode())
    count = 0
    if days:
        for row in db.execute("SELECT id FROM docgems.conversations WHERE " + EXPIRED +
                              " ORDER BY id", (uid, days)):
            signature.update(row["id"].bytes)
            count += 1
    return {"count": count, "preview_id": signature.hexdigest(), "current_days": current}


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE CHATS", "DELETE ACCOUNT"]


class Download(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=12, max_length=256)


def sessions(db, uid, session, crypto):
    rows = db.execute("SELECT protected, session_id, device, created_at, expires_at, digest=%s AS current "
                      "FROM docgems.sessions WHERE user_id=%s AND expires_at>now() ORDER BY created_at DESC",
                      (digest(session), uid)).fetchall()
    return [crypto.reveal("sessions", uid, row["session_id"], row) for row in rows]


def archive(stream, password, data, directory):
    import pyzipper
    with pyzipper.AESZipFile(stream, "w", compression=pyzipper.ZIP_DEFLATED,
                            encryption=pyzipper.WZ_AES) as out:
        out.setpassword(password.encode())
        out.setencryption(pyzipper.WZ_AES, nbits=256)
        # ZIP entry names are visible without the password. Hide originals in the encrypted manifest.
        data["documents"] = {}
        data["library"] = {}
        owner = directory.parent
        data["workspaces"] = {}
        number = 0
        for workspace, config in collection(owner).items():
            data["workspaces"][workspace] = config.model_dump()
            root = workspace_dir(owner, workspace) / "documents"
            for name, path in sources(root).items():
                number += 1
                entry = f"files/{number}"
                export_file(out, path, entry)
                data["documents"][entry] = name
                history = {}
                for i, old in enumerate(versions(root, path), 1):
                    key = f"history/{number}/{i}"
                    export_file(out, old, key)
                    history[key] = old.name.split("-")[0]
                data["library"][entry] = dict(workspace=workspace, labels=labels(root, path), versions=history)
        out.writestr("account.json", json.dumps(data, default=str, ensure_ascii=False, indent=2).encode())
    stream.seek(0)


def chunks(stream):
    try:
        while block := stream.read(1024 * 1024):
            yield block
    finally:
        stream.close()


class Privacy:
    def __init__(self, accounts, personal, app):
        self.accounts, self.personal, self.app = accounts, personal, app
        self.active = Counter()
        self.busy = set()
        self.epoch = 0
        self.removed = {}
        self.last_sweep = None

    def purge_audit(self):
        with self.accounts.connection() as db:
            db.execute("DELETE FROM docgems.sessions WHERE expires_at<=now()")
            if self.accounts.audit_days:
                db.execute("SELECT docgems.expire_audit(%s)", (self.accounts.audit_days,))

    def purge(self):
        self.purge_audit()
        # Re-read each policy under lock so withdrawing a retention rule takes effect.
        with self.accounts.connection() as db:
            owners = db.execute("SELECT id FROM docgems.profiles WHERE retention_days>0").fetchall()
        failures = 0
        for owner in owners:
            uid = owner["id"]
            try:
                with self.accounts.connection() as db:
                    row = db.execute("SELECT retention_days FROM docgems.profiles WHERE id=%s FOR UPDATE",
                                     (uid,)).fetchone()
                    if row and row["retention_days"]:
                        db.execute("SELECT set_config('docgems.account',%s,true)", (str(uid),))
                        expire(db, uid, row["retention_days"])
            except HTTPException:
                failures += 1
        if failures:
            logging.getLogger(__name__).warning("Chat cleanup failed for %d accounts. Retrying next hour.", failures)
        return failures

    async def schedule(self):
        while True:
            result = {"started": datetime.now(timezone.utc), "finished": None,
                      "retention_failures": None, "deletions_pending": None}
            self.last_sweep = result
            try:
                result["retention_failures"] = await run_in_threadpool(self.purge)
            except HTTPException:
                logging.getLogger(__name__).warning("Chat retention sweep failed. Retrying next hour.")
            try:
                result["deletions_pending"] = await run_in_threadpool(self.retry_deletions)
            except HTTPException:
                logging.getLogger(__name__).warning("Account cleanup unavailable. Retrying next hour.")
            result["finished"] = datetime.now(timezone.utc)
            await asyncio.sleep(3600)

    def enter(self, request, uid, epoch):
        if uid in self.busy or epoch < self.removed.get(uid, 0):
            raise HTTPException(409, "Account operation in progress. Retry shortly.")
        self.active[uid] += 1
        request.state.library_uid = uid

    def leave(self, uid):
        self.active[uid] -= 1
        if not self.active[uid]:
            del self.active[uid]

    @contextmanager
    def scope(self, request, *, deletion=False, recent=False):
        session = token(request)
        if not session:
            raise HTTPException(401, "Sign in first.")
        with self.accounts.connection() as db:
            if deletion:
                db.execute("SELECT pg_advisory_xact_lock(173701)")
            user = self.accounts.current(db, session, lock=True)
            uid = user["id"]
            if request.headers.get("x-docgems-account") != str(uid):
                raise HTTPException(401, "Reload your account.")
            if recent and not db.execute(
                    "SELECT 1 FROM docgems.sessions WHERE digest=%s AND user_id=%s "
                    "AND created_at > now()-interval '15 minutes'", (digest(session), uid)).fetchone():
                raise HTTPException(403, "Sign in again with Google and retry within 15 minutes.")
            db.execute("SELECT set_config('docgems.account',%s,true)", (str(uid),))
            yield db, uid, user

    async def exclusive(self, request, task, *args):
        account = await run_in_threadpool(self.accounts.profile, token(request))
        uid = str(account["id"])
        if request.headers.get("x-docgems-account") != uid:
            raise HTTPException(401, "Reload your account.")
        entry = self.personal.get(uid)
        if uid in self.busy or self.active[uid] or (entry and entry[2].locked()):
            raise HTTPException(409, "Wait for document and chat operations to finish, then retry.")
        path = self.root / uid
        if path.resolve() != self.root.resolve() / uid or (path / "documents").resolve() != path.resolve() / "documents":
            raise HTTPException(503, "Personal storage unavailable.")
        self.busy.add(uid)
        try:
            result = await run_in_threadpool(task, request, path, *args)
            if task == self.erase:
                self.epoch += 1
                self.removed[uid] = self.epoch
                self.personal.pop(uid, None)
                if entry:
                    for pipeline in entry[0].values():
                        self.app.state.libraries.pop(pipeline, None)
            return result
        except OSError:
            raise HTTPException(503, "Account storage unavailable. Please retry.") from None
        finally:
            self.busy.remove(uid)

    def export(self, request, path, password):
        with self.scope(request, recent=True) as (db, uid, user):
            expire(db, uid, user["retention_days"])
            data = dict(profile=user, sessions=sessions(db, uid, token(request), self.accounts.crypto))
            data["preferences"] = preferences.read(db, uid, self.accounts.crypto)[0].model_dump()
            from . import notifications
            if notifications.installed(db):
                data["notification_preferences"] = notifications.prefs(db, uid).model_dump()
                data["notifications"] = db.execute(
                    "SELECT kind,created_at,seen FROM docgems.notifications WHERE user_id=%s AND visible "
                    "ORDER BY created_at DESC", (uid,)).fetchall()
            for table, columns in [("conversations", "protected,id,title,updated_at,pinned,archived,workspace"),
                                   ("turns", "protected,id,conversation_id,question,action,response,created_at,feedback,revision"),
                                   ("daily_usage", "usage_day,questions,tokens")]:
                data[table] = db.execute(f"SELECT {columns} FROM docgems.{table} "
                                         "WHERE user_id=%s ORDER BY 1", (uid,)).fetchall()
            # Do not return organization transcripts after membership is revoked.
            if any(row["workspace"].startswith("org-") for row in data["conversations"]):
                from .teams import access
                allowed = set()
                for key in {r["workspace"] for r in data["conversations"] if r["workspace"].startswith("org-")}:
                    try:
                        access(db,uid,key)
                        allowed.add(key)
                    except HTTPException as exc:
                        if exc.status_code not in (403,404):
                            raise
                data["conversations"] = [row for row in data["conversations"]
                                         if not row["workspace"].startswith("org-") or row["workspace"] in allowed]
                visible = {row["id"] for row in data["conversations"]}
                data["turns"] = [row for row in data["turns"] if row["conversation_id"] in visible]
            for chat in data["conversations"]:
                self.accounts.crypto.reveal("conversations", uid, chat["id"], chat)
            for turn in data["turns"]:
                self.accounts.crypto.turn(uid, turn["conversation_id"], turn)
        stream = TemporaryFile()
        try:
            archive(stream, password.get_secret_value(), data, path / "documents")
            # A session might have been revoked while a large archive was being built.
            with self.scope(request):
                pass
            return StreamingResponse(chunks(stream), media_type="application/zip",
                                     headers={"Content-Disposition": 'attachment; filename="docgems.zip"'},
                                     background=BackgroundTask(stream.close))
        except BaseException:
            stream.close()
            raise

    def erase(self, request, path):
        with self.scope(request, deletion=True, recent=True) as (db, uid, user):
            from .organizations import installed
            if installed(db) and db.execute("SELECT 1 FROM docgems.organizations WHERE owner_id=%s", (uid,)).fetchone():
                raise HTTPException(409, "Transfer your organization before deleting this account.")
            if user["role"] == "super_admin":
                others = db.execute("SELECT id,email,display_name,protected FROM docgems.profiles WHERE id<>%s AND active "
                                    "AND role='super_admin'", (uid,)).fetchall()
                if not any(self.accounts.crypto.profile(row)["email"] in self.accounts.invited for row in others):
                    raise HTTPException(409, "Assign another active super admin before deleting this account.")
            if not self.accounts.delete_identity:
                raise HTTPException(503, "Account deletion is unavailable. Contact the operator to enable Auth cleanup.")
            db.execute("SELECT set_config('docgems.delete_session',%s,true)", (digest(token(request)),))
            db.execute("SELECT set_config('docgems.end_reason','account_deleted',true)")
            audit(db, uid, uid, "delete_account")
            if not db.execute("DELETE FROM docgems.profiles WHERE id=%s RETURNING id", (uid,)).fetchone():
                raise HTTPException(409, "Account deletion was not authorized.")
            if not db.execute("SELECT 1 FROM docgems.account_deletions WHERE user_id=%s AND email_digest IS NOT NULL",
                              (uid,)).fetchone():
                raise HTTPException(503, "Account cleanup was not scheduled.")
        # The trigger and cascades have committed. Never restore access after this point.
        return {"cleanup_pending": not self.cleanup(uid)}

    def cleanup(self, uid):
        try:
            with self.accounts.connection() as db:
                job = db.execute("SELECT files_done,auth_done FROM docgems.account_deletions "
                                 "WHERE user_id=%s AND email_digest IS NOT NULL FOR UPDATE", (uid,)).fetchone()
                if not job:
                    return True
                files = job["files_done"]
                auth = job["auth_done"]
                if not files:
                    path = self.root / str(uid)
                    try:
                        if path.resolve() == self.root.resolve() / str(uid):
                            try:
                                from .vector_migrate import purge_owner
                                from .document_storage import purge_replicas
                                from .index_worker import Writer, enabled
                                guard = Writer(path) if enabled() else None
                                if guard and not guard.acquire():
                                    raise RuntimeError("Indexing active")
                                try:
                                    if guard:
                                        db.execute("DELETE FROM docgems.document_jobs WHERE owner=%s OR actor=%s",
                                                   (str(uid), str(uid)))
                                    purge_replicas(path)
                                    purge_owner(path)
                                    shutil.rmtree(path)
                                finally:
                                    if guard:
                                        guard.release()
                            except FileNotFoundError:
                                pass
                            try:
                                path.lstat()
                            except FileNotFoundError:
                                files = True
                    except (OSError, RuntimeError, ValueError, KeyError):
                        pass
                if not auth and self.accounts.delete_identity:
                    auth = self.accounts.delete_identity(uid)
                db.execute("UPDATE docgems.account_deletions SET attempts=attempts+1,last_attempt_at=clock_timestamp(),"
                           "files_done=%s,auth_done=%s,"
                           "email_digest=CASE WHEN %s THEN NULL ELSE email_digest END WHERE user_id=%s",
                           (files, auth, files and auth, uid))
                if files and auth:
                    return True
        except HTTPException:
            pass
        logging.getLogger(__name__).warning("Account cleanup pending. Retrying next hour.")
        return False

    def retry_deletions(self):
        with self.accounts.connection() as db:
            jobs = db.execute("SELECT user_id FROM docgems.account_deletions "
                              "WHERE email_digest IS NOT NULL ORDER BY requested_at").fetchall()
        return sum(not self.cleanup(job["user_id"]) for job in jobs)

    def register(self, root):
        app = self.app
        self.root = root

        @app.get("/v1/privacy")
        def details(request: Request):
            with self.scope(request) as (db, uid, user):
                expire(db, uid, user["retention_days"])
                return dict(deletion_enabled=bool(self.accounts.delete_identity),
                            history_enabled=user["history_enabled"], retention_days=user["retention_days"],
                            acknowledged=user["privacy_version"] == POLICY, version=POLICY,
                            sessions=sessions(db, uid, token(request), self.accounts.crypto))

        @app.post("/v1/privacy/retention-preview")
        def preview(request: Request, change: RetentionRule):
            with self.scope(request) as (db, uid, user):
                return retention_preview(db, uid, user["retention_days"], change.retention_days)

        @app.post("/v1/privacy")
        def preferences(request: Request, change: Preferences):
            with self.scope(request) as (db, uid, user):
                current = user["retention_days"]
                days = change.retention_days
                if change.preview_id or (days and (not current or days < current)):
                    impact = retention_preview(db, uid, current, days)
                    if (impact["count"] or change.preview_id) and change.preview_id != impact["preview_id"]:
                        raise HTTPException(409, "Preview the affected chats again before saving.")
                db.execute("UPDATE docgems.profiles SET history_enabled=%s,retention_days=%s,"
                           "privacy_version=%s,privacy_accepted_at=CASE WHEN %s THEN now() END WHERE id=%s",
                           (change.history_enabled, change.retention_days, POLICY if change.acknowledge else None,
                            change.acknowledge, uid))
                expire(db, uid, change.retention_days)
                return {"updated": True}

        @app.post("/auth/logout-all")
        def logout_all(request: Request, response: Response):
            with self.scope(request) as (db, uid, _):
                current = db.execute("SELECT session_id FROM docgems.sessions WHERE user_id=%s "
                                     "AND digest=%s FOR UPDATE", (uid, digest(token(request)))).fetchone()
                if not current or request.headers.get("x-docgems-session") != str(current["session_id"]):
                    raise HTTPException(409, "Session changed. Reload before signing out.")
                db.execute("SELECT set_config('docgems.end_reason','logout_all',true)")
                db.execute("DELETE FROM docgems.sessions WHERE user_id=%s", (uid,))
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax", path="/")
            return {"signed_in": False}

        @app.post("/v1/privacy/sessions/{sid}/revoke")
        def revoke(request: Request, sid: UUID):
            with self.scope(request) as (db, uid, user):
                db.execute("SELECT set_config('docgems.end_reason','device_revoked',true)")
                result = db.execute("DELETE FROM docgems.sessions WHERE user_id=%s AND session_id=%s "
                                    "AND digest<>%s", (uid, sid, digest(token(request))))
                if not result.rowcount:
                    raise HTTPException(404, "Other session not found.")
                return {"revoked": True}

        @app.post("/v1/privacy/chats/clear")
        def clear(request: Request, change: Confirm):
            if change.confirmation != "DELETE CHATS":
                raise HTTPException(422, "Confirm chat deletion.")
            with self.scope(request) as (db, uid, user):
                result = db.execute("DELETE FROM docgems.conversations WHERE user_id=%s", (uid,))
                return {"removed": result.rowcount}

        @app.post("/v1/privacy/export")
        async def download(request: Request, change: Download):
            return await self.exclusive(request, self.export, change.password)

        @app.post("/v1/privacy/delete")
        async def delete(request: Request, change: Confirm, response: Response):
            if change.confirmation != "DELETE ACCOUNT":
                raise HTTPException(422, "Confirm account deletion.")
            result = await self.exclusive(request, self.erase)
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax", path="/")
            return result
