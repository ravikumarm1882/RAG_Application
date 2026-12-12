"""Per-account source storage limits and UTC usage counters."""
import logging
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException

from .runtime import measure


def positive(name, default):
    value = os.getenv(name, str(default)).strip()
    if not value.isdecimal() or int(value) < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return int(value)


def plans():
    premium = {str(UUID(item.strip())) for item in os.getenv("PREMIUM_USER_IDS", "").split(",")
               if item.strip()}
    tiers = {}
    for name, mb, files, daily, monthly in [
        ("FREE", 250, 25, 50, 1000), ("PREMIUM", 2048, 250, 500, 10000)
    ]:
        tiers[name] = dict(plan=name.lower(),
                           storage=positive(name + "_STORAGE_MB", mb) * 1024**2,
                           documents=positive(name + "_MAX_DOCUMENTS", files),
                           daily=positive(name + "_DAILY_QUESTIONS", daily),
                           monthly=positive(name + "_MONTHLY_QUESTIONS", monthly))

    def resolve(uid, settings):
        default = "premium" if uid in premium else "free"
        limits = tiers[settings.get("plan", default).upper()].copy()
        for key in ("daily", "monthly", "documents"):
            if key in settings:
                limits[key] = settings[key]
        if "storage_mb" in settings:
            limits["storage"] = settings["storage_mb"] * 1024**2
        return limits

    return resolve


def storage(files):
    return {"storage": sum(p.stat().st_size for p in files), "documents": len(files)}


class Usage:
    def __init__(self, accounts, uid, limits):
        self.accounts = accounts
        self.uid = uid
        self.limits = limits

    def check_upload(self, files, updates):
        current = {p: p for p in files}
        before = storage(current)
        after = storage({**current, **updates}.values())
        for key, label in (("documents", "Document count"), ("storage", "Storage")):
            if after[key] > max(self.limits[key], before[key]):
                raise HTTPException(413, f"{label} limit exceeded. Remove files or reduce the upload.")

    @contextmanager
    def connection(self):
        with self.accounts.connection() as db:
            db.execute("SELECT set_config('docgems.account', %s, true)", (self.uid,))
            yield db

    def counters(self, reserve=False):
        with self.connection() as db:
            if reserve:
                # Serialize the read and increment, including across UTC day boundaries.
                db.execute("SELECT id FROM docgems.profiles WHERE id=%s FOR UPDATE", (self.uid,))
            day = datetime.now(timezone.utc).date()
            counts = db.execute(
                "SELECT COALESCE(sum(questions) FILTER (WHERE usage_day=%s),0)::bigint AS daily, "
                "COALESCE(sum(questions),0)::bigint AS monthly, COALESCE(sum(tokens),0)::bigint AS tokens "
                "FROM docgems.daily_usage WHERE user_id=%s AND usage_day BETWEEN %s AND %s",
                (day, self.uid, day.replace(day=1), day)).fetchone()
            if reserve:
                for period in ("daily", "monthly"):
                    if counts[period] >= self.limits[period]:
                        raise HTTPException(429, f"{period.title()} question limit reached. "
                                            "Check My usage for reset information.")
                db.execute("INSERT INTO docgems.daily_usage AS u(user_id,usage_day,questions) "
                           "VALUES (%s,%s,1) ON CONFLICT(user_id,usage_day) "
                           "DO UPDATE SET questions=u.questions+1", (self.uid, day))
            return counts, day

    def record(self, stats, day):
        total = sum(stats.get(p + "_tokens", 0) for p in ("local", "ollama", "gemini", "groq"))
        if total > 0:
            try:
                with self.connection() as db:
                    db.execute("INSERT INTO docgems.daily_usage AS u(user_id,usage_day,tokens) "
                               "VALUES (%s,%s,%s) ON CONFLICT(user_id,usage_day) "
                               "DO UPDATE SET tokens=u.tokens+EXCLUDED.tokens", (self.uid, day, total))
            except HTTPException:
                # A completed index or answer must not be rolled back on a telemetry failure.
                logging.getLogger(__name__).warning("Token usage could not be recorded.")

    def run(self, fn, *args, question=False, **kwargs):
        day = self.counters(True)[1] if question else datetime.now(timezone.utc).date()
        with measure() as stats:
            try:
                return fn(*args, **kwargs)
            finally:
                self.record(stats, day)

    def dashboard(self, totals):
        counts, day = self.counters()
        used = {**counts, **totals}
        warnings = [key for key in ("storage", "documents", "daily", "monthly")
                    if used[key] * 100 >= self.limits[key] * 80]
        return dict(limits=self.limits, used=used, warnings=warnings, day=day)
