"""Organization lifecycle, delegated library access and usage controls."""
from contextvars import ContextVar
from email.message import EmailMessage
import os
import smtplib
import ssl
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from .organizations import require, scope

actor = ContextVar("organization_actor", default=None)


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    branding: str = Field(default="", max_length=180)


class Status(BaseModel):
    action: Literal["suspend", "activate", "delete", "cancel", "leave"]
    confirm: str = ""


class Budget(BaseModel):
    plan: Literal["free", "premium"] = "free"
    members: int = Field(25, ge=1, le=100000)
    daily: int = Field(50, ge=1, le=1000000)
    monthly: int = Field(1000, ge=1, le=10000000)
    documents: int = Field(25, ge=1, le=100000)
    storage_mb: int = Field(250, ge=1, le=1000000)


class Cap(BaseModel):
    daily: int | None = Field(None, ge=1, le=1000000)


class Space(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["shared", "team", "private", "document"]


class Grant(BaseModel):
    role: Literal["viewer", "editor", "remove"]


def event(db, org, uid, action, target=None):
    db.execute("INSERT INTO docgems.organization_events(org_id,actor,action,target) VALUES (%s,%s,%s,%s)",
               (org, uid, action, str(target) if target else None))


def owner_limit(db, uid):
    # Serialize concurrent creation and transfers for the same recipient.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(uid),))
    previous = db.execute("SELECT current_setting('docgems.account',true) AS uid").fetchone()["uid"]
    db.execute("SELECT set_config('docgems.account',%s,true)",(str(uid),))
    n = db.execute("SELECT count(*) AS n FROM docgems.organizations WHERE owner_id=%s", (uid,)).fetchone()["n"]
    db.execute("SELECT set_config('docgems.account',%s,true)",(previous,))
    if n >= int(os.getenv("DOCGEMS_MAX_ORGANIZATIONS", "1")):
        raise HTTPException(409, "Organization ownership limit reached.")


def active(db, org):
    row = db.execute("SELECT * FROM docgems.organizations WHERE id=%s", (org,)).fetchone()
    if not row or row["suspended"] or row["delete_after"]:
        raise HTTPException(403, "Organization is inactive.")
    return row


def access(db, uid, key):
    org, _, sid = key[4:].partition(".")
    role = require(db, uid, UUID(org))
    row = active(db, org)
    if sid:
        space = db.execute("""SELECT s.*,g.role FROM docgems.team_spaces s
            LEFT JOIN docgems.team_grants g ON s.org_id=g.org_id AND g.space_id=s.id AND g.user_id=%s
            WHERE s.org_id=%s AND s.id=%s""", (uid, org, sid)).fetchone()
        if not space:
            raise HTTPException(404, "Workspace unavailable.")
        if space["kind"] != "shared" and str(space["creator"]) != str(uid):
            if space["kind"] == "private" or not space["role"]:
                raise HTTPException(404, "Workspace unavailable.")
            if space["role"] == "viewer":
                role = "viewer"
        row["name"] = space["name"]
        row["kind"] = space["kind"]
    return row, role


def deliver(email, code):
    host = os.getenv("DOCGEMS_SMTP_HOST")
    if not host:
        return False
    if not os.getenv("DOCGEMS_SMTP_FROM"):
        raise HTTPException(503, "Configure the SMTP sender.")
    msg = EmailMessage()
    msg["Subject"] = "DocGems organization invitation"
    msg["From"] = os.environ["DOCGEMS_SMTP_FROM"]
    msg["To"] = email
    msg.set_content("Sign in to DocGems and open Organizations. Accept or decline within 48 hours using this code:\n"+code)
    try:
        with smtplib.SMTP_SSL(host, int(os.getenv("DOCGEMS_SMTP_PORT","465")),
                              context=ssl.create_default_context(), timeout=8) as client:
            if os.getenv("DOCGEMS_SMTP_USER"):
                client.login(os.environ["DOCGEMS_SMTP_USER"], os.environ["DOCGEMS_SMTP_PASSWORD"])
            client.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        raise HTTPException(503, "Invitation delivery failed. Check mail settings and retry.") from None


def register(router, privacy):
    @router.post("/{org}/profile")
    def profile(request: Request, org: UUID, change: Profile):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            active(db, org)
            if not change.name.strip():
                raise HTTPException(422, "Name required.")
            db.execute("UPDATE docgems.organizations SET name=%s, branding=%s WHERE id=%s",
                       (change.name.strip(), change.branding, org))
            event(db, org, uid, "profile")

    @router.post("/{org}/status")
    def status(request: Request, org: UUID, change: Status):
        with privacy.scope(request, recent=change.action=="delete") as (db, uid, _):
            role = require(db, uid, org, manage=change.action!="leave")
            row = db.execute("SELECT * FROM docgems.organizations WHERE id=%s FOR UPDATE", (org,)).fetchone()
            if change.action == "leave":
                if require(db, uid, org) == "owner":
                    raise HTTPException(409, "Transfer ownership before leaving.")
                db.execute("DELETE FROM docgems.organization_members WHERE org_id=%s AND user_id=%s", (org,uid))
            elif role != "owner":
                raise HTTPException(403, "Owner required.")
            elif change.action == "delete":
                if change.confirm != row["name"]:
                    raise HTTPException(422, "Type the exact organization name.")
                db.execute("UPDATE docgems.organizations SET delete_after=now()+interval '30 days' WHERE id=%s",(org,))
            elif change.action == "cancel":
                db.execute("UPDATE docgems.organizations SET delete_after=NULL WHERE id=%s",(org,))
            else:
                db.execute("UPDATE docgems.organizations SET suspended=%s WHERE id=%s",(change.action=="suspend",org))
            db.execute("DELETE FROM docgems.organization_invites WHERE org_id=%s",(org,))
            event(db, org, uid, change.action)

    @router.post("/{org}/budget")
    def budget(request: Request, org: UUID, change: Budget):
        from psycopg.types.json import Jsonb
        with privacy.scope(request) as (db, uid, user):
            if user["role"] != "super_admin":
                raise HTTPException(403, "Platform super administrator required.")
            scope(db, org)
            if not db.execute("UPDATE docgems.organizations SET limits=%s WHERE id=%s RETURNING id",
                              (Jsonb(change.model_dump()), org)).fetchone():
                raise HTTPException(404, "Organization unavailable.")
            event(db, org, uid, "budget")

    @router.post("/{org}/members/{member}/cap")
    def cap(request: Request, org: UUID, member: UUID, change: Cap):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            if not db.execute("""UPDATE docgems.organization_members SET daily_cap=%s
                    WHERE org_id=%s AND user_id=%s AND (role NOT IN ('owner','admin') OR %s)
                    RETURNING user_id""", (change.daily, org, member, require(db,uid,org)=="owner")).fetchone():
                raise HTTPException(403, "Cannot manage this member.")
            event(db, org, uid, "member.cap", member)

    @router.post("/{org}/spaces")
    def create_space(request: Request, org: UUID, change: Space):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            active(db, org)
            sid = uuid4()
            if not change.name.strip():
                raise HTTPException(422, "Name required.")
            db.execute("INSERT INTO docgems.team_spaces VALUES (%s,%s,%s,%s,%s)",
                       (org,sid,change.name.strip(),change.kind,uid))
            event(db, org, uid, "workspace.create", sid)
            return {"id": sid}

    @router.post("/{org}/spaces/{sid}/{member}")
    def grant(request: Request, org: UUID, sid: UUID, member: UUID, change: Grant):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            active(db, org)
            if not db.execute("""SELECT 1 FROM docgems.team_spaces s JOIN docgems.organization_members m
                    ON m.org_id=s.org_id WHERE s.org_id=%s AND s.id=%s AND s.creator=%s
                    AND s.kind IN ('team','document') AND m.user_id=%s AND m.user_id<>s.creator""",
                    (org,sid,uid,member)).fetchone():
                raise HTTPException(403, "Only the workspace creator can delegate access.")
            if change.role == "remove":
                db.execute("DELETE FROM docgems.team_grants WHERE org_id=%s AND space_id=%s AND user_id=%s",
                           (org,sid,member))
            else:
                db.execute("""INSERT INTO docgems.team_grants VALUES (%s,%s,%s,%s)
                    ON CONFLICT(org_id,space_id,user_id) DO UPDATE SET role=EXCLUDED.role""",
                    (org,sid,member,change.role))
            event(db, org, uid, "workspace."+change.role, str(sid)+"/"+str(member))
