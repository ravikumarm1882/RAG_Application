"""Organization membership is independent of the platform administration role."""
from datetime import datetime, timezone
from hashlib import sha256
import secrets
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .usage import Usage
from .workspaces import Settings

PREFIX = "org-"
MANAGERS = ("owner", "admin")
Role = Literal["admin", "editor", "viewer"]


class Name(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)


class Invitation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=254)
    role: Role = "viewer"


class Acceptance(BaseModel):
    code: str = Field(min_length=1, max_length=128)


class Change(BaseModel):
    role: Literal["admin", "editor", "viewer", "remove", "owner"]


def installed(db):
    return db.execute("SELECT to_regclass('docgems.organizations') IS NOT NULL AS ok").fetchone()["ok"]


def ensure(db):
    if not installed(db):
        raise HTTPException(503, "Apply migration 014 to enable organizations.")


def scope(db, org):
    db.execute("SELECT set_config('docgems.tenant',%s,true)", (str(org),))


def require(db, uid, org, *, manage=False):
    # The caller sets the authenticated account in this transaction. Check membership
    # before enabling the tenant policy, even for a platform super administrator.
    row = db.execute("SELECT role FROM docgems.organization_members WHERE org_id=%s AND user_id=%s",
                     (org, uid)).fetchone()
    if not row:
        raise HTTPException(404, "Organization unavailable.")
    if manage and row["role"] not in MANAGERS:
        raise HTTPException(403, "Organization administrator required.")
    scope(db, org)
    if manage:
        db.execute("SELECT id FROM docgems.organizations WHERE id=%s FOR UPDATE", (org,))
        row = db.execute("SELECT role FROM docgems.organization_members WHERE org_id=%s AND user_id=%s",
                         (org, uid)).fetchone()
        if not row or row["role"] not in MANAGERS:
            raise HTTPException(403, "Organization administrator required.")
    return row["role"]


def authorize(accounts, uid, key, write):
    org = UUID(key[len(PREFIX):])
    with accounts.connection() as db:
        db.execute("SELECT set_config('docgems.account',%s,true)", (uid,))
        role = require(db, uid, org)
        if write and role == "viewer":
            raise HTTPException(403, "Only editors and managers can change shared documents.")
        row = db.execute("SELECT name FROM docgems.organizations WHERE id=%s", (org,)).fetchone()
        return Settings(name=row["name"])


class SharedUsage(Usage):
    """One storage budget and one UTC question counter across the organization."""

    def counters(self, reserve=False):
        with self.accounts.connection() as db:
            scope(db, self.uid)
            if reserve:
                db.execute("SELECT id FROM docgems.organizations WHERE id=%s FOR UPDATE", (self.uid,))
            day = datetime.now(timezone.utc).date()
            counts = db.execute("""
                SELECT coalesce(sum(questions) FILTER (WHERE usage_day=%s),0)::bigint AS daily,
                       coalesce(sum(questions),0)::bigint AS monthly,coalesce(sum(tokens),0)::bigint AS tokens
                FROM docgems.organization_usage WHERE org_id=%s AND usage_day BETWEEN %s AND %s
            """, (day, self.uid, day.replace(day=1), day)).fetchone()
            if reserve:
                for period in ("daily", "monthly"):
                    if counts[period] >= self.limits[period]:
                        raise HTTPException(429, f"Organization {period} question limit reached.")
                db.execute("""INSERT INTO docgems.organization_usage AS u(org_id,usage_day,questions)
                              VALUES (%s,%s,1) ON CONFLICT(org_id,usage_day)
                              DO UPDATE SET questions=u.questions+1""", (self.uid, day))
            return counts, day

    def record(self, stats, day):
        amount = sum(stats.get(p + "_tokens", 0) for p in ("local", "ollama", "gemini", "groq"))
        if not amount:
            return
        try:
            with self.accounts.connection() as db:
                scope(db, self.uid)
                db.execute("""INSERT INTO docgems.organization_usage AS u(org_id,usage_day,tokens)
                              VALUES (%s,%s,%s) ON CONFLICT(org_id,usage_day)
                              DO UPDATE SET tokens=u.tokens+EXCLUDED.tokens""", (self.uid, day, amount))
        except HTTPException:
            import logging
            logging.getLogger(__name__).warning("Organization token reporting unavailable.")


def proof(code, email):
    return sha256((code + "|" + email.strip().casefold()).encode()).digest()


def register(app, privacy):
    from fastapi import APIRouter
    router = APIRouter(prefix="/v1/organizations")

    @router.get("")
    def organizations(request: Request):
        with privacy.scope(request) as (db, uid, _):
            ensure(db)
            return db.execute("""
                SELECT o.id,o.name,m.role FROM docgems.organization_members m
                JOIN docgems.organizations o ON o.id=m.org_id
                WHERE m.user_id=%s ORDER BY o.name,o.id
            """, (uid,)).fetchall()

    @router.post("", status_code=201)
    def create(request: Request, change: Name):
        with privacy.scope(request) as (db, uid, _):
            ensure(db)
            org = uuid4()
            scope(db, org)
            if not db.execute("""INSERT INTO docgems.organizations(id,name,owner_id) VALUES (%s,%s,%s)
                                 ON CONFLICT(owner_id) DO NOTHING RETURNING id""",
                              (org, change.name, uid)).fetchone():
                raise HTTPException(409, "You already own an organization.")
            db.execute("INSERT INTO docgems.organization_members VALUES (%s,%s,'owner')", (org, uid))
            return {"id": org, "name": change.name, "role": "owner"}

    @router.post("/accept")
    def accept(request: Request, change: Acceptance):
        code = change.code.strip()
        try:
            org = UUID(code.split(".")[0])
        except ValueError:
            raise HTTPException(404, "Invalid or expired invitation.") from None
        with privacy.scope(request) as (db, uid, user):
            ensure(db)
            scope(db, org)
            db.execute("SELECT id FROM docgems.organizations WHERE id=%s FOR UPDATE", (org,))
            invite = db.execute("""
                DELETE FROM docgems.organization_invites WHERE org_id=%s AND proof=%s AND expires_at>now()
                RETURNING role
            """, (org, proof(code, user["email"]))).fetchone()
            if not invite:
                raise HTTPException(404, "Invalid or expired invitation.")
            if not db.execute("""INSERT INTO docgems.organization_members VALUES (%s,%s,%s)
                                 ON CONFLICT DO NOTHING RETURNING user_id""", (org, uid, invite["role"])).fetchone():
                raise HTTPException(409, "Already a member.")
            return {"id": org}

    @router.get("/{org}/members")
    def members(request: Request, org: UUID):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            rows = db.execute("""
                SELECT p.id,p.display_name,p.email,p.protected,m.role AS membership
                FROM docgems.organization_members m JOIN docgems.profiles p ON p.id=m.user_id
                WHERE org_id=%s ORDER BY p.id
            """, (org,)).fetchall()
            for row in rows:
                privacy.accounts.crypto.profile(row)
            invites = db.execute("""SELECT id,role,expires_at FROM docgems.organization_invites
                                    WHERE org_id=%s AND expires_at>now() ORDER BY expires_at""", (org,)).fetchall()
            return {"members": [{"id": r["id"], "name": r["display_name"], "email": r["email"],
                                 "role": r["membership"]} for r in rows], "invites": invites}

    @router.post("/{org}/invite")
    def issue(request: Request, org: UUID, change: Invitation):
        with privacy.scope(request) as (db, uid, user):
            role = require(db, uid, org, manage=True)
            if role != "owner" and change.role == "admin":
                raise HTTPException(403, "Only an owner can appoint admins.")
            email = change.email.lower()
            if email == user["email"].lower() or email not in privacy.accounts.invited:
                raise HTTPException(422, "Choose another eligible DocGems account.")
            code = str(org) + "." + secrets.token_urlsafe(32)
            invitation = uuid4()
            db.execute("""INSERT INTO docgems.organization_invites(id,org_id,issuer,proof,role)
                          VALUES (%s,%s,%s,%s,%s)""", (invitation, org, uid, proof(code, email), change.role))
            return {"id": invitation, "code": code}

    @router.post("/{org}/invites/{invitation}/revoke")
    def revoke(request: Request, org: UUID, invitation: UUID):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            db.execute("DELETE FROM docgems.organization_invites WHERE id=%s AND org_id=%s", (invitation, org))
            return {"revoked": True}

    @router.post("/{org}/members/{member}")
    def update(request: Request, org: UUID, member: UUID, change: Change):
        with privacy.scope(request) as (db, uid, _):
            actor = require(db, uid, org, manage=True)
            target = db.execute("SELECT role FROM docgems.organization_members WHERE org_id=%s AND user_id=%s",
                                (org, member)).fetchone()
            if not target:
                raise HTTPException(404, "Member unavailable.")
            if target["role"] == "owner" or (actor != "owner" and
                    (target["role"] == "admin" or change.role in MANAGERS)):
                raise HTTPException(403, "Only the owner can manage administrators or transfer ownership.")
            if change.role == "owner":
                if db.execute("SELECT 1 FROM docgems.organizations WHERE owner_id=%s", (member,)).fetchone():
                    raise HTTPException(409, "This member already owns an organization.")
                from psycopg.errors import UniqueViolation
                try:
                    db.execute("UPDATE docgems.organizations SET owner_id=%s WHERE id=%s", (member, org))
                except UniqueViolation:
                    raise HTTPException(409, "This member already owns an organization.") from None
                db.execute("UPDATE docgems.organization_members SET role='admin' WHERE org_id=%s AND user_id=%s",
                           (org, uid))
            if change.role == "remove":
                db.execute("DELETE FROM docgems.organization_members WHERE org_id=%s AND user_id=%s", (org, member))
            else:
                db.execute("UPDATE docgems.organization_members SET role=%s WHERE org_id=%s AND user_id=%s",
                           (change.role, org, member))
            # Prevent old grants from restoring prior access after changes.
            db.execute("DELETE FROM docgems.organization_invites WHERE org_id=%s", (org,))
            return {"updated": True}

    app.include_router(router)
