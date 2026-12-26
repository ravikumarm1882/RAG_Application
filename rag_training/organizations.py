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
    decline: bool = False
    code: str = Field(min_length=1, max_length=128)


class Change(BaseModel):
    role: Literal["admin", "editor", "viewer", "remove", "owner"]


def installed(db):
    return db.execute("SELECT to_regclass('docgems.organizations') IS NOT NULL AS ok").fetchone()["ok"]


def ensure(db):
    if not installed(db) or not db.execute("SELECT to_regclass('docgems.team_spaces') AS ok").fetchone()["ok"]:
        raise HTTPException(503, "Apply migrations 014 and 015 to enable organizations.")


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


def authorize(accounts, uid, key, write, route="", target=None):
    from .teams import access, event
    org = UUID(key[4:].split(".")[0])
    with accounts.connection() as db:
        db.execute("SELECT set_config('docgems.account',%s,true)", (uid,))
        ensure(db)
        row, role = access(db, uid, key)
        if write and role == "viewer":
            raise HTTPException(403, "Only editors and managers can change shared documents.")
        if route in ("/v1/documents/preview","/v1/documents/download","/v1/documents/analyze",
                     "/v1/ask","/v1/retrieve","/v1/chats/send") or write:
            event(db, org, uid, "requested."+route.split("/")[-1], target or key)
        return Settings(name=row["name"]), row["limits"], row.get("kind")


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
                from .teams import actor
                uid = actor.get()
                if not uid:
                    raise HTTPException(403, "Missing organization identity.")
                member = db.execute("SELECT daily_cap FROM docgems.organization_members WHERE org_id=%s AND user_id=%s",
                                    (self.uid,uid)).fetchone()
                if not member:
                    raise HTTPException(403, "Membership required.")
                n = db.execute("""INSERT INTO docgems.member_usage AS m VALUES (%s,%s,%s,1)
                        ON CONFLICT(org_id,user_id,usage_day) DO UPDATE SET questions=m.questions+1
                        RETURNING questions""",(self.uid,uid,day)).fetchone()["questions"]
                if member["daily_cap"] and n > member["daily_cap"]:
                    raise HTTPException(429,"Member daily limit reached.")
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
    from . import teams
    router = APIRouter(prefix="/v1/organizations")

    @router.get("")
    def organizations(request: Request):
        with privacy.scope(request) as (db, uid, _):
            ensure(db)
            rows = db.execute("""
                SELECT o.id,o.name,o.branding,o.suspended,o.delete_after,m.role FROM docgems.organization_members m
                JOIN docgems.organizations o ON o.id=m.org_id
                WHERE m.user_id=%s ORDER BY o.name,o.id
            """, (uid,)).fetchall()

            for row in rows:
                scope(db,row["id"])
                row["spaces"] = db.execute("""
                    SELECT s.id,s.name,s.kind,s.creator,
                      CASE WHEN g.role='viewer' THEN 'viewer' ELSE %s::text END AS role
                    FROM docgems.team_spaces s LEFT JOIN docgems.team_grants g
                    ON g.org_id=s.org_id AND g.space_id=s.id AND g.user_id=%s
                    WHERE s.org_id=%s AND (s.kind='shared' OR s.creator=%s OR
                    (s.kind<>'private' AND g.role IS NOT NULL)) ORDER BY s.name
                """,(row["role"],uid,row["id"],uid)).fetchall()
            return rows

    @router.post("", status_code=201)
    def create(request: Request, change: Name):
        with privacy.scope(request) as (db, uid, _):
            ensure(db)
            org = uuid4()
            scope(db, org)
            teams.owner_limit(db,uid)
            db.execute("INSERT INTO docgems.organizations(id,name,owner_id) VALUES (%s,%s,%s)",
                       (org, change.name, uid))
            teams.event(db,org,uid,"created")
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
                RETURNING role,id
            """, (org, proof(code, user["email"]))).fetchone()
            if not invite:
                raise HTTPException(404, "Invalid or expired invitation.")
            teams.event(db,org,uid,"declined" if change.decline else "accepted",invite["id"])
            if change.decline:
                return {"declined": True}
            limits = teams.active(db,org)["limits"]
            n = db.execute("SELECT count(*) AS n FROM docgems.organization_members WHERE org_id=%s",(org,)).fetchone()["n"]
            if n >= limits.get("members",25):
                raise HTTPException(409,"Member limit reached.")
            if not db.execute("""INSERT INTO docgems.organization_members VALUES (%s,%s,%s)
                                 ON CONFLICT DO NOTHING RETURNING user_id""", (org, uid, invite["role"])).fetchone():
                raise HTTPException(409, "Already a member.")
            return {"id": org}

    @router.get("/{org}/members")
    def members(request: Request, org: UUID):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            rows = db.execute("""
                SELECT p.id,p.display_name,p.email,p.protected,m.daily_cap,m.role AS membership
                FROM docgems.organization_members m JOIN docgems.profiles p ON p.id=m.user_id
                WHERE org_id=%s ORDER BY p.id
            """, (org,)).fetchall()
            for row in rows:
                privacy.accounts.crypto.profile(row)
            invites = db.execute("""SELECT id,role,expires_at FROM docgems.organization_invites
                                    WHERE org_id=%s AND expires_at>now() ORDER BY expires_at""", (org,)).fetchall()
            activity = db.execute("""SELECT action,actor,target,occurred_at FROM docgems.organization_events
                    WHERE org_id=%s ORDER BY occurred_at DESC LIMIT 100""",(org,)).fetchall()
            counts = db.execute("""SELECT user_id,sum(questions) AS n FROM docgems.member_usage
                    WHERE org_id=%s AND usage_day>=date_trunc('month',now() AT TIME ZONE 'UTC')::date
                    GROUP BY user_id""",(org,)).fetchall()
            used = {r["user_id"]:int(r["n"]) for r in counts}
            grants = db.execute("""SELECT g.* FROM docgems.team_grants g JOIN docgems.team_spaces s
                   ON g.space_id=s.id AND g.org_id=s.org_id WHERE g.org_id=%s AND s.creator=%s""",(org,uid)).fetchall()
            return {"events":activity, "grants":grants, "members": [{"id": r["id"], "name": r["display_name"], "email": r["email"],
                                 "role": r["membership"], "daily_cap":r["daily_cap"], "monthly":used.get(r["id"],0)} for r in rows], "invites": invites}

    @router.post("/{org}/invite")
    def issue(request: Request, org: UUID, change: Invitation):
        with privacy.scope(request) as (db, uid, user):
            role = require(db, uid, org, manage=True)
            if role != "owner" and change.role == "admin":
                raise HTTPException(403, "Only an owner can appoint admins.")
            email = change.email.lower()
            if (email == user["email"].lower() or email not in privacy.accounts.invited
                    or any(c in email for c in ",;<>\r\n") or email.count("@")!=1):
                raise HTTPException(422, "Choose another eligible DocGems account.")
            code = str(org) + "." + secrets.token_urlsafe(32)
            invitation = uuid4()
            teams.active(db,org)
            recipient = proof(str(org),email)
            prior = db.execute("SELECT role FROM docgems.organization_invites WHERE org_id=%s AND recipient=%s",
                               (org,recipient)).fetchone()
            if prior and prior["role"]=="admin" and role!="owner":
                raise HTTPException(403,"Owner required.")
            db.execute("DELETE FROM docgems.organization_invites WHERE org_id=%s AND recipient=%s",(org,recipient))
            db.execute("""INSERT INTO docgems.organization_invites(id,org_id,issuer,proof,role,recipient)
                          VALUES (%s,%s,%s,%s,%s,%s)""", (invitation,org,uid,proof(code,email),change.role,recipient))
            teams.event(db,org,uid,"resent" if prior else "invited",invitation)
            from .notifications import invitation as notify_invitation
            sent = notify_invitation(db, privacy.accounts, email, code)
            return {"id":invitation,"sent":sent,**({} if sent else {"code":code})}

    @router.post("/{org}/invites/{invitation}/revoke")
    def revoke(request: Request, org: UUID, invitation: UUID):
        with privacy.scope(request) as (db, uid, _):
            require(db, uid, org, manage=True)
            if not db.execute("DELETE FROM docgems.organization_invites WHERE id=%s AND org_id=%s RETURNING id",
                              (invitation, org)).fetchone():
                raise HTTPException(404,"Invitation unavailable.")
            teams.event(db,org,uid,"revoked",invitation)
            return {"revoked": True}

    @router.post("/{org}/members/{member}")
    def update(request: Request, org: UUID, member: UUID, change: Change):
        with privacy.scope(request) as (db, uid, _):
            actor = require(db, uid, org, manage=True)
            teams.active(db,org)
            target = db.execute("SELECT role FROM docgems.organization_members WHERE org_id=%s AND user_id=%s",
                                (org, member)).fetchone()
            if not target:
                raise HTTPException(404, "Member unavailable.")
            if target["role"] == "owner" or (actor != "owner" and
                    (target["role"] == "admin" or change.role in MANAGERS)):
                raise HTTPException(403, "Only the owner can manage administrators or transfer ownership.")
            if change.role == "owner":
                teams.owner_limit(db,member)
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
            teams.event(db,org,uid,"member."+change.role,member)
            return {"updated": True}

    teams.register(router,privacy)
    app.include_router(router)
