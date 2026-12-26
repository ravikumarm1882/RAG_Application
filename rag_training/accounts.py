"""PostgreSQL account boundary. The browser never receives database credentials."""
import os
import secrets
from uuid import uuid4
from contextlib import contextmanager
from hashlib import sha256

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .session_audit import changed, options
from .database_crypto import DatabaseCrypto, DocumentKeyError

FIELDS = "p.protected, p.id, p.email, p.display_name, p.role, p.active, p.created_at, p.last_login, p.quota_settings"


def digest(token):
    return sha256(token.encode()).hexdigest()


def audit(db, actor, target, action, allowed=True, details=None):
    db.execute("INSERT INTO docgems.audit_logs(actor,target,action,outcome,details) VALUES (%s,%s,%s,%s,%s)",
               (actor, target, action, "allowed" if allowed else "denied", Jsonb(details or {})))


class Accounts:
    def __init__(self, dsn, invited, bootstrap, retention_default=90, delete_identity=None):
        self.audit_ip, self.audit_days = options()
        self.crypto = DatabaseCrypto()
        self.dsn = dsn
        self.pool = None
        self.invited = invited
        self.bootstrap = bootstrap
        self.retention_default = retention_default
        self.delete_identity = delete_identity

    @staticmethod
    def connection_options():
        return dict(row_factory=dict_row, connect_timeout=5, prepare_threshold=None)

    def open_pool(self):
        # Start only in the web server lifespan. One-off account tools use direct connections.
        from psycopg_pool import ConnectionPool
        size = int(os.getenv("DOCGEMS_DB_POOL_SIZE", "6"))
        if not 0 <= size <= 32:
            raise ValueError("DOCGEMS_DB_POOL_SIZE must be between 0 and 32.")
        if size and self.pool is None:
            self.pool = ConnectionPool(self.dsn, kwargs=self.connection_options(), min_size=0,
                                       max_size=size, max_waiting=32, timeout=5, max_idle=120,
                                       check=ConnectionPool.check_connection, open=False)
            self.pool.open()

    def close_pool(self):
        pool, self.pool = self.pool, None
        if pool is not None:
            pool.close(timeout=2)

    @contextmanager
    def connection(self):
        try:
            pool = self.pool
            # Each checkout owns one transaction. RLS settings use set_config(..., true).
            with (pool.connection() if pool else psycopg.connect(self.dsn, **self.connection_options())) as db:
                self.crypto.check(db)
                yield db
        except DocumentKeyError:
            raise HTTPException(503, "Account encryption unavailable. Check database keys and migration.") from None
        except psycopg.Error:
            raise HTTPException(503, "Account database unavailable.") from None

    def failed_login(self, reason, context):
        with self.connection() as db:
            anonymous = uuid4()
            self.login_event(db, anonymous, context, reason)

    @staticmethod
    def login_event(db, uid, context, denied=""):
        details = dict(context)
        if denied:
            details["reason"] = denied
            if db.execute("SELECT 1 FROM docgems.audit_logs WHERE action='login' AND outcome='denied' "
                          "AND occurred_at>=now()-interval '10 minutes' LIMIT 1 OFFSET 3").fetchone():
                details["alert"] = "Repeated failed sign-ins on server"
        else:
            prior = db.execute("SELECT details FROM docgems.audit_logs WHERE target=(SELECT audit_alias "
                               "FROM docgems.profiles WHERE id=%s) AND action='login' AND outcome='allowed' "
                               "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
            if context and prior and prior["details"] and changed(prior["details"], details):
                details["alert"] = "Different browser or device"
        audit(db, uid, uid, "login", not denied, details)

    def sign_in(self, uid, email, lifetime, device="Unknown browser", context=None):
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
            registration = db.execute("INSERT INTO docgems.profiles(id,email,display_name,retention_days,protected) "
                       "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                       (uid, fields["email"], fields["display_name"], self.retention_default, fields["protected"]))
            user = self.crypto.profile(db.execute("SELECT id,email,display_name,protected,active,role "
                                                  "FROM docgems.profiles WHERE id=%s FOR UPDATE", (uid,)).fetchone())
            self.login_event(db, uid, context or {}, "" if user["active"] else "suspended")
            if user["active"]:
                if uid == self.bootstrap and user["role"] != "super_admin":
                    db.execute("UPDATE docgems.profiles SET role='super_admin' WHERE id=%s", (uid,))
                    audit(db, uid, uid, "bootstrap_super_admin")
                user["email"] = email
                fields = self.crypto.protect("profiles", uid, uid, user)
                db.execute("UPDATE docgems.profiles SET email=%s,protected=%s,last_login=now() WHERE id=%s",
                           (fields["email"], fields["protected"], uid))
                db.execute("SELECT set_config('docgems.end_reason','session_limit',true)")
                db.execute("DELETE FROM docgems.sessions WHERE expires_at<=now() OR digest IN "
                           "(SELECT digest FROM docgems.sessions WHERE user_id=%s "
                           "ORDER BY created_at DESC OFFSET 2)", (uid,))
                sid = uuid4()
                fields = self.crypto.protect("sessions", uid, sid, dict(device=device))
                db.execute("INSERT INTO docgems.sessions(digest,user_id,expires_at,device,session_id,protected,audit_context) "
                           "VALUES (%s,%s,now()+%s * interval '1 second',%s,%s,%s,%s)",
                           (digest(token), uid, lifetime, fields["device"], sid, fields["protected"], Jsonb(context or {})))
                from .notifications import enqueue
                if registration.rowcount:
                    enqueue(db, uid, "welcome")
                enqueue(db, uid, "signin")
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

    def session_info(self, token, *, page=False):
        with self.connection() as db:
            user = self.current(db, token)
            row = db.execute("SELECT session_id, floor(extract(epoch FROM expires_at-now()))::int AS expires_in "
                             "FROM docgems.sessions WHERE digest=%s AND expires_at>now()", (digest(token),)).fetchone()
            if not row:
                raise HTTPException(401, "Sign in again.")
            alert = db.execute("SELECT 1 FROM docgems.audit_logs WHERE details ? 'alert' "
                               "AND occurred_at>=now()-interval '24 hours' AND target="
                               "(SELECT audit_alias FROM docgems.profiles WHERE id=%s) LIMIT 1",
                               (user["id"],)).fetchone()
            from .notifications import installed
            unread = db.execute("SELECT count(*) AS n FROM docgems.notifications WHERE user_id=%s "
                                "AND visible AND NOT seen", (user["id"],)).fetchone()["n"] if installed(db) else None
            return dict(**row, id=user["id"], display_name=user["display_name"], role=user["role"], unread=unread,
                        sign_in_alert=bool(alert), **({"history_enabled": user["history_enabled"]} if page else {}))

    def logout(self, token, expected=None):
        with self.connection() as db:
            db.execute("SELECT set_config('docgems.end_reason','logout',true)")
            row = db.execute("DELETE FROM docgems.sessions WHERE digest=%s "
                             "AND (%s::text IS NULL OR session_id::text=%s) RETURNING user_id",
                             (digest(token), expected, expected)).fetchone()
            if expected is not None and not row:
                raise HTTPException(409, "Session changed. Reload before signing out.")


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
                db.execute("SELECT set_config('docgems.end_reason',%s,true)", (action,))
                db.execute("DELETE FROM docgems.sessions WHERE user_id=%s", (target,))
                from .notifications import enqueue
                enqueue(db, target, "access")
                return {"updated": True}
        raise HTTPException(403, "Account action denied.")

    def report(self, token, offset, search=""):
        with self.connection() as db:
            actor = self.current(db, token)
            if actor["role"] == "user":
                raise HTTPException(403, "Administrator required.")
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
