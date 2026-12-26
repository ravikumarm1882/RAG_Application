"""Single-worker operations dashboard. Never collect prompts, tenant IDs or exception text."""
import asyncio
from collections import deque
from email.message import EmailMessage
import json
import logging
import os
import smtplib
import ssl
from threading import Lock
import time

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .accounts import audit
from .diagnostics import Timings


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    warning: int = Field(80, ge=1, le=98)
    critical: int = Field(95, ge=2, le=100)
    errors: int = Field(5, ge=1, le=10000)
    latency_ms: int = Field(30000, ge=100, le=600000)
    backup_hours: int = Field(30, ge=1, le=8760)

    @model_validator(mode="after")
    def ordered(self):
        if self.warning >= self.critical:
            raise ValueError("Warning must be lower than critical.")
        return self


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value), encoding="utf8")
    temp.replace(path)


def read(path, default):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else default


def notify(items):
    message = EmailMessage()
    message["From"] = os.environ["DOCGEMS_SMTP_FROM"]
    message["To"] = os.environ["DOCGEMS_ALERT_TO"]
    message["Subject"] = "DocGems service health update"
    message.set_content("\n".join(items))
    with smtplib.SMTP_SSL(os.environ["DOCGEMS_SMTP_HOST"], int(os.getenv("DOCGEMS_SMTP_PORT", "465")),
                          context=ssl.create_default_context(), timeout=8) as smtp:
        if os.getenv("DOCGEMS_SMTP_USER"):
            smtp.login(os.environ["DOCGEMS_SMTP_USER"], os.environ["DOCGEMS_SMTP_PASSWORD"])
        smtp.send_message(message)


def probe(fn):
    try:
        return bool(fn())
    except Exception:
        return False


class Monitor:
    def __init__(self, root):
        self.root = root
        self.lock = Lock()
        self.times = {name: Timings() for name in ("request", "search", "ranking", "generation", "ttft")}
        self.failures = deque(maxlen=10000)
        self.latest = {}
        self.enabled = os.getenv("DOCGEMS_MONITORING", "false").lower() == "true"
        self.email = bool(os.getenv("DOCGEMS_ALERT_TO"))
        self.backups = os.getenv("DOCGEMS_BACKUPS", "false").lower() == "true"

    def record(self, seconds, status):
        self.times["request"].add(seconds)
        if status >= 500:
            with self.lock:
                self.failures.append(time.monotonic())

    def state(self):
        return read(self.root / "health.json", {"active": {}, "history": [], "pending": {}})

    def limits(self):
        return Limits(**read(self.root / "limits.json", {}))

    def backup(self):
        return read(self.root / "backup.json", {})

    def report(self):
        with self.lock:
            state = self.state()
            return dict(enabled=self.enabled, email=self.email, backups=self.backups,
                        requested=(self.root / "requested").exists(), backup=self.backup(),
                        limits=self.limits().model_dump(), latest=self.latest,
                        timings={k: v.report() for k, v in self.times.items()},
                        active=state["active"], history=state["history"], undelivered=len(state["pending"]))

    def evaluate(self, services, resources, failed_jobs):
        now = int(time.time())
        with self.lock:
            state = self.state()
            limits = self.limits()
            errors = sum(t > time.monotonic() - 300 for t in self.failures)
            self.latest = dict(at=now, services=services, resources=resources, errors=errors, failed_jobs=failed_jobs)
            levels = {name: "critical" for name, ok in services.items() if not ok}
            for name, value in resources.items():
                if value >= limits.warning:
                    levels[name] = "critical" if value >= limits.critical else "warning"
            if errors >= limits.errors:
                levels["API errors"] = "critical"
            if failed_jobs:
                levels["Indexing"] = "warning"
            timing = self.times["request"].report()
            if timing["samples"] >= 5 and timing["p95_ms"] >= limits.latency_ms:
                levels["Response time"] = "warning"
            if self.backups:
                backup = self.backup()
                if not backup.get("ok") or now - backup.get("at", 0) > limits.backup_hours * 3600:
                    levels["Backup"] = "critical"
            active = state["active"]
            for name in sorted(set(levels) | set(active)):
                level = levels.get(name, "recovered")
                if active.get(name, {}).get("level") == level:
                    continue
                item = dict(name=name, at=now, level=level)
                state["history"] = [item, *state["history"][:99]]
                if level == "recovered":
                    active.pop(name)
                else:
                    active[name] = dict(item, acknowledged=False)
                if self.email:
                    state["pending"][name] = level
            save(self.root / "health.json", state)
            pending = state["pending"].copy()
        if not self.email or not pending:
            return
        try:
            notify([f"{n} - {v}" for n, v in pending.items()])
        except Exception:
            logging.getLogger(__name__).warning("Operations notification pending. Check SMTP settings.")
        else:
            with self.lock:
                state = self.state()
                state["pending"] = {}
                save(self.root / "health.json", state)

    def sample(self, app, accounts, private):
        import psutil
        from . import vector_cloud, model_management

        def database():
            with accounts.connection() as db:
                return db.execute("SELECT 1").fetchone()

        services = {"PostgreSQL": probe(database)}
        if vector_cloud.backend() == vector_cloud.CLOUD:
            services["Qdrant"] = probe(lambda: vector_cloud.validate(probe=True))
        if private:
            services["Ollama"] = probe(lambda: model_management.inference_model() in model_management.tags())
            services["Embeddings"] = probe(lambda: model_management.installed(model_management.embedding()))
        jobs = sum(lib.latest.get("state") == "failed" for lib in app.state.libraries.copy().values())
        workers = getattr(app.state, "workers", None)
        if workers:
            services["Index workers"] = probe(workers.online)
            jobs += sum(row["state"] == "dead" for row in workers.queue.history())
        self.evaluate(services, {"CPU": psutil.cpu_percent(interval=0.2),
                      "Memory": psutil.virtual_memory().percent, "Disk": psutil.disk_usage(os.getcwd()).percent}, jobs)

    async def run(self, app, accounts, private):
        while True:
            try:
                await asyncio.to_thread(self.sample, app, accounts, private)
            except Exception:
                logging.getLogger(__name__).warning("Operations sampling failed. Check configuration and storage.")
            await asyncio.sleep(60)


def register(app, accounts, privacy, authorize, root, private):
    monitor = Monitor(root.parent / "operations")
    app.state.monitor = monitor
    app.state.monitor_private = private

    @app.get("/admin/operations")
    def operations(request: Request):
        with accounts.connection() as db:
            if authorize(db, request)["role"] != "super_admin":
                raise HTTPException(403, "Super admin required.")
        report = monitor.report()
        report["storage"] = read(monitor.root / "storage.json", {})
        workers = getattr(app.state, "workers", None)
        if workers:
            report.update(jobs=workers.queue.history(), workers=workers.online())
        return report

    @app.post("/admin/operations/jobs/{job}/{action}")
    def manage_job(request: Request, job: str, action: str):
        workers = getattr(app.state, "workers", None)
        if not workers or action not in ("prioritize", "cancel", "retry"):
            raise HTTPException(404, "Action unavailable.")
        permit(request, "operations_job_" + action)
        workers.queue.change(job, action)
        return {"saved": True}

    def permit(request, action):
        with privacy.scope(request, recent=True) as (db, uid, actor):
            if actor["role"] != "super_admin":
                raise HTTPException(403, "Super admin required.")
            audit(db, uid, uid, action)

    @app.post("/admin/operations/limits")
    def configure(request: Request, limits: Limits):
        permit(request, "operations_limits")
        with monitor.lock:
            save(monitor.root / "limits.json", limits.model_dump())
        return {"saved": True}

    @app.post("/admin/operations/acknowledge")
    def acknowledge(request: Request, name: str, at: int):
        permit(request, "operations_ack")
        with monitor.lock:
            state = monitor.state()
            item = state["active"].get(name)
            if not item or item["at"] != at:
                raise HTTPException(409, "Alert changed. Refresh.")
            item["acknowledged"] = True
            save(monitor.root / "health.json", state)
        return {"saved": True}

    @app.post("/admin/operations/backup")
    def request_backup(request: Request):
        permit(request, "operations_backup")
        if not monitor.backups:
            raise HTTPException(409, "Backups disabled.")
        monitor.root.mkdir(parents=True, exist_ok=True)
        with monitor.lock:
            (monitor.root / "requested").touch()
        return {"requested": True}
