"""PostgreSQL account boundary. The browser never receives database credentials."""
import secrets
from uuid import uuid4
from contextlib import contextmanager
from hashlib import sha256

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .database_crypto import DatabaseCrypto, DocumentKeyError

FIELDS = "p.protected, p.id, p.email, p.display_name, p.role, p.active, p.created_at, p.last_login, p.quota_settings"


def digest(token):
    return sha256(token.encode()).hexdigest()


def audit(db, actor, target, action, allowed=True):
    db.execute("INSERT INTO docgems.audit_logs(actor,target,action,outcome) VALUES (%s,%s,%s,%s)",
               (actor, target, action, "allowed" if allowed else "denied"))


class Accounts:
    def __init__(self, dsn, invited, bootstrap, retention_default=90, delete_identity=None):
        self.crypto = DatabaseCrypto()
        self.dsn = dsn
        self.invited = invited
        self.bootstrap = bootstrap
        self.retention_default = retention_default
        self.delete_identity = delete_identity

    @contextmanager
    def connection(self):
        try:
            with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5,
                                 prepare_threshold=None) as db:
                self.crypto.check(db)
                yield db
        except DocumentKeyError:
            raise HTTPException(503, "Account encryption unavailable. Check database keys and migration.") from None
        except psycopg.Error:
            raise HTTPException(503, "Account database unavailable.") from None

    def sign_in(self, uid, email, lifetime, device="Unknown browser"):
        if email not in self.invited:
            raise HTTPException(403, "Invitation required.")
        token = secrets.token_urlsafe(32)
        with self.connection() as db:
            # Serialize registration with deletion, including callbacks already in flight.
            db.execute("SELECT pg_advisory_xact_lock(173701)")
            if db.execute("SELECT 1 FROM docgems.account_deletions WHERE user_id=%s OR email_digest=%s",
                          (uid, digest(email))).fetchone():
                raise HTTPException(409, "Account deleted or cleanup pending.")
            fields = self.crypto.protect("profiles", uid, uid, dict(email=email, display_name=email.split("@")[0][:80]))
            db.execute("INSERT INTO docgems.profiles(id,email,display_name,retention_days,protected) "
                       "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                       (uid, fields["email"], fields["display_name"], self.retention_default, fields["protected"]))
            user = self.crypto.profile(db.execute("SELECT id,email,display_name,protected,active,role "
                                                  "FROM docgems.profiles WHERE id=%s FOR UPDATE", (uid,)).fetchone())
            audit(db, uid, uid, "login", user["active"])
            if user["active"]:
                if uid == self.bootstrap and user["role"] != "super_admin":
                    db.execute("UPDATE docgems.profiles SET role='super_admin' WHERE id=%s", (uid,))
                    audit(db, uid, uid, "bootstrap_super_admin")
                user["email"] = email
                fields = self.crypto.protect("profiles", uid, uid, user)
                db.execute("UPDATE docgems.profiles SET email=%s,protected=%s,last_login=now() WHERE id=%s",
                           (fields["email"], fields["protected"], uid))
                db.execute("DELETE FROM docgems.sessions WHERE expires_at<=now() OR digest IN "
                           "(SELECT digest FROM docgems.sessions WHERE user_id=%s "
                           "ORDER BY created_at DESC OFFSET 2)", (uid,))
                sid = uuid4()
                fields = self.crypto.protect("sessions", uid, sid, dict(device=device))
                db.execute("INSERT INTO docgems.sessions(digest,user_id,expires_at,device,session_id,protected) "
                           "VALUES (%s,%s,now()+%s * interval '1 second',%s,%s,%s)",
                           (digest(token), uid, lifetime, fields["device"], sid, fields["protected"]))
                return token
        raise HTTPException(403, "Account suspended.")

    def current(self, db, token, lock=False):
        user = db.execute(f"SELECT {FIELDS},p.history_enabled,p.retention_days,p.privacy_version,p.privacy_accepted_at FROM docgems.profiles p JOIN docgems.sessions s "
                          "ON p.id=s.user_id WHERE s.digest=%s AND s.expires_at>now() AND p.active"
                          + (" FOR UPDATE OF p" if lock else ""), (digest(token),)).fetchone()
        if not user or self.crypto.profile(user)["email"] not in self.invited:
            raise HTTPException(401, "Sign in with an invited Google account.")
        return user

    def profile(self, token, name=None, *, include_preferences=False):
        if not token:
            raise HTTPException(401, "Sign in first.")
        with self.connection() as db:
            user = self.current(db, token, lock=name is not None)
            if include_preferences:
                from .preferences import read
                db.execute("SELECT set_config('docgems.account',%s,true)", (str(user["id"]),))
                user["preferences"] = read(db, user["id"], self.crypto)[0]
            if name is not None:
                user["display_name"] = name
                fields = self.crypto.protect("profiles", user["id"], user["id"], user)
                db.execute("UPDATE docgems.profiles SET display_name=%s,protected=%s WHERE id=%s",
                           (fields["display_name"], fields["protected"], user["id"]))
            return user

    def logout(self, token):
        with self.connection() as db:
            row = db.execute("DELETE FROM docgems.sessions WHERE digest=%s RETURNING user_id",
                             (digest(token),)).fetchone()
            if row:
                audit(db, row["user_id"], row["user_id"], "logout")

    def manage(self, token, target, *, role=None, active=None, settings=None):
        with self.connection() as db:
            # Serialize privileged edits, including checks against simultaneous demotions.
            db.execute("SELECT pg_advisory_xact_lock(173701)")
            actor = self.current(db, token, lock=True)
            row = db.execute("SELECT role FROM docgems.profiles WHERE id=%s FOR UPDATE",
                             (target,)).fetchone()
            action = "role:" + role if role else ("activate" if active else "suspend")
            if settings is not None:
                action = "limits:" + (",".join(f"{k}={v}" for k, v in settings.items()) or "inherit")
            allowed = bool(row and actor["id"] != target and (
                actor["role"] == "super_admin" or
                (actor["role"] == "admin" and row["role"] == "user" and role is None)))
            audit(db, actor["id"], target, action, allowed)
            if allowed:
                if settings is not None:
                    db.execute("UPDATE docgems.profiles SET quota_settings=%s WHERE id=%s",
                               (Jsonb(settings), target))
                    return {"updated": True}
                db.execute("UPDATE docgems.profiles SET role=COALESCE(%s,role), "
                           "active=COALESCE(%s,active) WHERE id=%s", (role, active, target))
                db.execute("DELETE FROM docgems.sessions WHERE user_id=%s", (target,))
                return {"updated": True}
        raise HTTPException(403, "Account action denied.")

    def report(self, token, log, offset, search=""):
        with self.connection() as db:
            actor = self.current(db, token)
            if actor["role"] == "user":
                raise HTTPException(403, "Administrator required.")
            if log:
                sql = ("SELECT id,occurred_at,actor,target,action,outcome FROM docgems.audit_logs "
                       "WHERE pseudonymized ORDER BY id DESC")
                return db.execute(sql + " LIMIT 50 OFFSET %s", (offset,)).fetchall()
            if self.crypto.ring:
                results = []
                term = search.casefold()
                with db.cursor(name="account_search") as cursor:
                    cursor.execute(f"SELECT {FIELDS} FROM docgems.profiles p ORDER BY p.created_at DESC,p.id")
                    for row in cursor:
                        self.crypto.profile(row)
                        if term in row["email"].casefold() or term in row["display_name"].casefold() or str(row["id"]) == search:
                            if offset:
                                offset -= 1
                            else:
                                results.append(row)
                                if len(results) == 50:
                                    break
                return results
            rows = db.execute(
                f"SELECT {FIELDS} FROM docgems.profiles p "
                "WHERE strpos(lower(p.email),lower(%s))>0 OR strpos(lower(p.display_name),lower(%s))>0 "
                "OR p.id::text=%s ORDER BY p.created_at DESC,p.id LIMIT 50 OFFSET %s",
                (search, search, search, offset)).fetchall()
            return [self.crypto.profile(row) for row in rows]
