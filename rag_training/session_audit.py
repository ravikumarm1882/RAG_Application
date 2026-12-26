"""Bounded device labels and a single-worker journal for password deployments."""
import csv
import hashlib
import io
import ipaddress
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone

from fastapi import Response


def options():
    ip = os.getenv("DOCGEMS_AUDIT_IP", "off")
    days = int(os.getenv("DOCGEMS_AUDIT_RETENTION_DAYS", "0"))
    if ip not in ("off", "masked") or (days and not 30 <= days <= 3650):
        raise ValueError("Use audit IP off or masked and retention 0 or 30 through 3650 days.")
    return ip, days


def metadata(request, ip):
    agent = request.headers.get("user-agent", "")
    browser = next((name for token, name in [("Edg", "Edge"), ("Firefox/", "Firefox"),
                    ("FxiOS/", "Firefox"), ("Chrome/", "Chrome"), ("CriOS/", "Chrome"),
                    ("Safari/", "Safari")] if token in agent), "Browser")
    platform = next((name for name in ("Android", "iPhone", "iPad", "Windows", "Macintosh", "Linux")
                     if name in agent), "Unknown")
    device = ("Tablet" if "iPad" in agent or ("Android" in agent and "Mobile" not in agent)
              else "Phone" if platform in ("Android", "iPhone")
              else "Desktop" if platform != "Unknown" else "Unknown")
    data = dict(browser=browser, platform=platform, device=device)
    if ip == "masked" and request.client:
        try:
            addr = ipaddress.ip_address(request.client.host)
            addr = getattr(addr, "ipv4_mapped", None) or addr
            data["network"] = str(ipaddress.ip_network((addr, 24 if addr.version == 4 else 48), strict=False))
        except ValueError:
            pass
    return data


def download(rows, kind):
    fields = ["occurred_at", "action", "outcome", "actor", "target", "browser", "platform", "device",
              "network", "reason", "duration_seconds", "alert"]
    def values():
        yield fields
        for row in rows:
            flat = {**row, **row["details"]}
            cells = []
            for key in fields:
                value = str(flat.get(key, ""))
                if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
                    value = "'" + value
                cells.append(value)
            yield cells
    if kind == "csv":
        out = io.StringIO(newline="")
        csv.writer(out).writerows(values())
        content = out.getvalue().encode("utf-8-sig")
        mime = "text/csv"
    else:
        from openpyxl import Workbook
        book = Workbook(write_only=True)
        sheet = book.create_sheet("Audit")
        for row in values():
            sheet.append(row)
        buf = io.BytesIO()
        book.save(buf)
        content = buf.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="docgems-audit.{kind}"'})


class PasswordJournal:
    """The password server has no PostgreSQL or admin roles. Store no raw usernames."""
    def __init__(self):
        self.ip, self.days = options()
        self.path = Path(".rag/password-audit.sqlite3")
        self.path.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, salt BLOB);
                CREATE TABLE IF NOT EXISTS events (at REAL, alias TEXT, action TEXT, outcome TEXT, details TEXT);
                CREATE INDEX IF NOT EXISTS event_owner ON events(alias,at);
                CREATE INDEX IF NOT EXISTS event_time ON events(at);
                CREATE TABLE IF NOT EXISTS active (sid TEXT PRIMARY KEY, alias TEXT, started REAL, expiry REAL, details TEXT);
            """)
            db.execute("INSERT OR IGNORE INTO settings VALUES (1,?)", (secrets.token_bytes(32),))
            self.salt = db.execute("SELECT salt FROM settings WHERE id=1").fetchone()[0]
        self.sweep("restart")

    def alias(self, username):
        return hashlib.blake2b(username.encode(), key=self.salt, digest_size=16).hexdigest()

    def login(self, username, request, reason, sid=None, lifetime=0):
        now, alias = time.time(), self.alias(username)
        details = metadata(request, self.ip)
        with closing(sqlite3.connect(self.path)) as db, db:
            if sid:
                previous = db.execute("SELECT details FROM events WHERE alias=? AND action='login' "
                                      "AND outcome='allowed' ORDER BY at DESC LIMIT 1", (alias,)).fetchone()
                if previous and changed(json.loads(previous[0]), details):
                    details["alert"] = "Different browser or device"
                db.execute("INSERT INTO active VALUES (?,?,?,?,?)",
                           (sid, alias, now, now + lifetime, json.dumps(details)))
            else:
                details["reason"] = reason
                failures = db.execute("SELECT count(*) FROM events WHERE action='login' AND outcome='denied' "
                                      "AND at>=?", (now-600,)).fetchone()[0]
                if failures >= 4:
                    details["alert"] = "Repeated failed sign-ins on server"
            if details.get("alert"):
                logging.getLogger(__name__).warning("DocGems sign-in alert: %s", details["alert"])
            db.execute("INSERT INTO events VALUES (?,?,?,?,?)",
                       (now, alias, "login", "allowed" if sid else "denied", json.dumps(details)))

    def sweep(self, reason="", sid=None):
        now = time.time()
        with closing(sqlite3.connect(self.path)) as db, db:
            rows = db.execute("SELECT * FROM active WHERE sid=? OR expiry<=? OR ? IN ('restart','shutdown')",
                              (sid, now, reason)).fetchall()
            for key, alias, start, expiry, raw in rows:
                ended = min(expiry, now)
                cause = "expired" if now >= expiry else reason
                event = cause if cause in ("logout", "logout_all") else (
                    "session_expired" if cause == "expired" else "session_revoked")
                data = json.loads(raw)
                data.pop("alert", None)
                data.update(reason=cause, duration_seconds=max(0, int(ended-start)))
                db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (ended, alias, event, "allowed", json.dumps(data)))
                db.execute("DELETE FROM active WHERE sid=?", (key,))
            if self.days:
                db.execute("DELETE FROM events WHERE at<?", (now-self.days*86400,))

    def alert(self, username):
        with closing(sqlite3.connect(self.path)) as db:
            return bool(db.execute("SELECT 1 FROM events WHERE alias=? AND at>=? AND "
                                   "json_extract(details, '$.alert') IS NOT NULL LIMIT 1",
                                   (self.alias(username), time.time()-86400)).fetchone())

    def history(self, username, offset):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT at,action,outcome,details FROM events WHERE alias=? "
                              "ORDER BY at DESC LIMIT 50 OFFSET ?", (self.alias(username), offset))
            return [dict(occurred_at=datetime.fromtimestamp(at, timezone.utc), action=action,
                         outcome=outcome, details=json.loads(raw)) for at, action, outcome, raw in rows]


def changed(before, after):
    return any(before.get(k) != after.get(k) for k in ("platform", "browser", "device"))
