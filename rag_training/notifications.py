"""Account-scoped inbox and durable transactional email. Never persist mail bodies."""
import asyncio
import logging
import os
import re
import time
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response, Query
import httpx
from pydantic import BaseModel, ConfigDict, StrictBool

LOG = logging.getLogger(__name__)
MESSAGES = {
    "welcome": ("Welcome to DocGems", "Open Documents to upload your first file, then ask a question in Chat."),
    "access": ("DocGems account access updated", "An administrator updated your role or access. Contact your administrator if this was unexpected."),
    "signin": ("New DocGems sign-in", "If this was not you, sign out on all devices and review your Google account."),
    "invitation": ("Organization invitation", "Open Organizations and use the code from your inviter. Codes expire in 48 hours."),
    "complete": ("Document processing complete", "Your document library has been updated."),
    "failed": ("Document processing stopped", "Open Documents to review the issue and retry."),
}


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inbox_documents: StrictBool = True
    email_documents: StrictBool = False
    email_security: StrictBool = True
    email_invitations: StrictBool = True


def configured():
    provider = os.getenv("DOCGEMS_EMAIL_PROVIDER", "off")
    if provider not in ("off", "resend"):
        raise ValueError("Unsupported business email provider")
    if provider == "resend":
        if (not os.getenv("RESEND_API_KEY", "").strip()
                or not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+", os.getenv("DOCGEMS_EMAIL_FROM", ""))):
            raise ValueError("Set RESEND_API_KEY and a verified sender address")
        return True
    return False


class DeliveryError(Exception):
    def __init__(self, retry):
        self.retry = retry


def send(address, title, text, identifier):
    if not configured():
        raise DeliveryError(False)
    try:
        result = httpx.post("https://api.resend.com/emails", timeout=8, follow_redirects=False,
                            headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"],
                                     "Idempotency-Key": "docgems/" + str(identifier)},
                            json={"from": os.environ["DOCGEMS_EMAIL_FROM"], "to": [address],
                                  "subject": title, "text": text})
    except httpx.RequestError:
        raise DeliveryError(True) from None
    if not result.is_success:
        raise DeliveryError(result.status_code in (408, 429) or result.status_code >= 500)


def installed(db):
    return bool(db.execute("SELECT 1 WHERE to_regclass('docgems.notifications') IS NOT NULL").fetchone())


def prefs(db, uid):
    row = db.execute("SELECT inbox_documents,email_documents,email_security,email_invitations "
                     "FROM docgems.notification_preferences WHERE user_id=%s", (uid,)).fetchone()
    return Preferences(**(row or {}))


def allowed(kind, options):
    if kind in ("complete", "failed"):
        return options.email_documents
    return kind == "welcome" or (kind in ("signin", "access") and options.email_security)


def enqueue(db, uid, kind):
    if not installed(db):
        return
    options = prefs(db, uid)
    visible = kind not in ("complete", "failed") or options.inbox_documents
    mail = configured() and allowed(kind, options)
    if visible or mail:
        db.execute("INSERT INTO docgems.notifications(user_id,kind,visible,delivery) VALUES(%s,%s,%s,%s)",
                   (uid, kind, visible, "pending" if mail else "off"))


def document(accounts, actor, success):
    if accounts is None:
        return
    try:
        with accounts.connection() as db:
            enqueue(db, UUID(str(actor)), "complete" if success else "failed")
    except Exception:
        LOG.warning("Document notification unavailable")


def invitation(db, accounts, email, code):
    from . import teams
    from .accounts import digest
    if installed(db):
        row = db.execute("SELECT id FROM docgems.profiles WHERE email=%s AND active",
                         (digest(email) if accounts.crypto.ring else email,)).fetchone()
        if row:
            enqueue(db, row["id"], "invitation")
            if not prefs(db, row["id"]).email_invitations:
                return False
    if not configured():
        return teams.deliver(email, code)
    try:
        send(email, "DocGems organization invitation",
             "Sign in to DocGems and open Organizations. Accept or decline within 48 hours using this code.\n"
             + code + "\n" + os.environ["DOCGEMS_ORIGIN"], uuid4())
    except DeliveryError:
        raise HTTPException(503, "Invitation delivery failed. Check the sender and retry.") from None
    return True


def dispatch(accounts):
    with accounts.connection() as db:
        row = db.execute("""WITH candidate AS (
            SELECT id FROM docgems.notifications WHERE delivery IN ('pending','sending') AND due<=now()
            ORDER BY due,id LIMIT 1 FOR UPDATE SKIP LOCKED)
            UPDATE docgems.notifications n SET delivery='sending', attempts=attempts+1,
            due=now()+interval '2 minutes' FROM candidate c WHERE n.id=c.id
            RETURNING n.id,n.user_id,n.kind,n.attempts,n.created_at,
            n.created_at < now()-interval '12 hours' AS stale""").fetchone()
        if not row:
            return False
        uid = row["user_id"]
        profile = db.execute("SELECT id,email,display_name,protected FROM docgems.profiles WHERE id=%s AND active",
                             (uid,)).fetchone()
        recipient = accounts.crypto.profile(profile)["email"] if profile else None
        deliver = (recipient in accounts.invited and not row["stale"] and configured()
                   and allowed(row["kind"], prefs(db, uid)))
    state = "off"
    if deliver:
        title, text = MESSAGES[row["kind"]]
        try:
            send(recipient, title, text + "\n" + row["created_at"].isoformat() + "\n" +
                 os.environ["DOCGEMS_ORIGIN"], row["id"])
            state = "accepted"
        except DeliveryError as error:
            state = "pending" if error.retry and row["attempts"] < 5 else "failed"
            if state == "failed":
                LOG.warning("Business email delivery failed. Check provider settings.")
    with accounts.connection() as db:
        db.execute("""UPDATE docgems.notifications SET delivery=%s,due=now()+%s*interval '1 second'
                      WHERE id=%s AND attempts=%s AND delivery='sending'""",
                   (state, 15*2**min(row["attempts"], 6), row["id"], row["attempts"]))
    return True


def maintain(accounts):
    with accounts.connection() as db:
        if not installed(db):
            return False
        db.execute("DELETE FROM docgems.notifications WHERE created_at<now()-interval '90 days'")
        return True


async def run(accounts):
    next_check = 0
    while True:
        try:
            if time.monotonic() >= next_check:
                if not await asyncio.to_thread(maintain, accounts):
                    await asyncio.sleep(60)
                    continue
                next_check = time.monotonic() + 3600
            busy = await asyncio.to_thread(dispatch, accounts) if configured() else False
            await asyncio.sleep(1 if busy else 15)
        except Exception:
            LOG.warning("Notification service unavailable. Check migration 017 and mail settings.")
            await asyncio.sleep(60)


def register(app, privacy):
    @app.get("/v1/notifications")
    def inbox(request: Request, response: Response, offset: int = Query(0, ge=0)):
        response.headers["Cache-Control"] = "private, no-store"
        with privacy.scope(request) as (db, uid, _):
            if not installed(db):
                raise HTTPException(503, "Notifications require database migration 017.")
            rows = db.execute("""SELECT id,kind,created_at,seen FROM docgems.notifications
                WHERE user_id=%s AND visible ORDER BY created_at DESC,id DESC LIMIT 21 OFFSET %s""",
                (uid, offset)).fetchall()
            unread = db.execute("SELECT count(*) AS n FROM docgems.notifications "
                                "WHERE user_id=%s AND visible AND NOT seen", (uid,)).fetchone()["n"]
            return dict(items=[dict(row, title=MESSAGES[row["kind"]][0], text=MESSAGES[row["kind"]][1])
                               for row in rows[:20]], more=len(rows)>20, unread=unread, preferences=prefs(db, uid),
                        email=configured(), invitations=configured() or bool(os.getenv("DOCGEMS_SMTP_HOST")))

    @app.post("/v1/notifications/read")
    def mark(request: Request, item: UUID | None = None):
        with privacy.scope(request) as (db, uid, _):
            if not installed(db):
                raise HTTPException(503, "Notifications unavailable.")
            sql = "UPDATE docgems.notifications SET seen=true WHERE visible AND user_id=%s"
            if item:
                if not db.execute(sql+" AND id=%s", (uid, item)).rowcount:
                    raise HTTPException(404, "Notification unavailable.")
            else:
                db.execute(sql+" AND NOT seen", (uid,))
            return {"saved": True}

    @app.post("/v1/notifications/preferences")
    def update(request: Request, options: Preferences):
        with privacy.scope(request) as (db, uid, _):
            if not installed(db):
                raise HTTPException(503, "Notifications unavailable.")
            db.execute("""INSERT INTO docgems.notification_preferences
                (user_id,inbox_documents,email_documents,email_security,email_invitations) VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT(user_id) DO UPDATE SET inbox_documents=excluded.inbox_documents,
                email_documents=excluded.email_documents,email_security=excluded.email_security,
                email_invitations=excluded.email_invitations""", (uid, options.inbox_documents,
                options.email_documents, options.email_security, options.email_invitations))
            return {"saved": True}
