"""Durable local/hosted indexing. Claims store IDs only, staged metadata stays with its tenant."""
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time
from uuid import uuid4, UUID

from fastapi import HTTPException
import portalocker

from . import catalog, document_crypto as crypto
from .job_queue import Queue, setting
from .usage import Usage, plans


def enabled():
    return os.getenv("DOCGEMS_JOB_QUEUE", "false") == "true"


class Writer:
    """Coordinate API and worker processes on the same persistent filesystem."""
    def __init__(self, owner):
        key = hashlib.sha256(str(owner.resolve()).encode()).hexdigest()
        self.file = Path(".rag/worker-locks") / key
        self.local = Lock()

    def acquire(self, blocking=False):
        if not self.local.acquire(blocking=blocking):
            return False
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.guard = portalocker.Lock(self.file, timeout=0, fail_when_locked=True)
            self.guard.acquire()
            return True
        except portalocker.exceptions.LockException:
            self.local.release()
            return False
        except BaseException:
            self.local.release()
            raise

    def release(self):
        self.guard.release()
        self.local.release()

    def locked(self):
        if not self.acquire():
            return True
        self.release()
        return False


def digest(path):
    if not path.exists():
        return None
    with path.open("rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest()


def identity(pipeline):
    if hasattr(pipeline, "owner"):
        return pipeline.owner.name, pipeline.workspace
    return "local", "default"


def spool(root, job):
    if not re.fullmatch("[0-9a-f]{32}", job):
        raise ValueError("Invalid job")
    path = root / (".upload-job-" + job)
    if path.is_symlink() or path.resolve().parent != root.resolve():
        raise ValueError("Unsafe spool")
    return path


class Workers:
    def __init__(self, accounts, base, local=None):
        self.accounts, self.base, self.local = accounts, base, local
        self.queue = Queue(accounts, Path(".rag/operations/index.sqlite"))
        self.plan = plans()
        self.closed = Event()
        self.threads = []

    def root(self, row):
        from . import workspaces
        if self.local:
            if (row["owner"], row["workspace"]) != ("local", "default"):
                raise ValueError("Wrong local scope")
            return self.base
        owner, key = row["owner"], row["workspace"]
        if owner.startswith("org-"):
            if key.partition(".")[0] != owner:
                raise ValueError("Mismatched workspace")
            key = key.partition(".")[2] or "default"
        elif owner != row["actor"]:
            raise ValueError("Mismatched account")
        if str(UUID(owner.removeprefix("org-"))) != owner.removeprefix("org-"):
            raise ValueError("Invalid owner")
        if key != "default" and str(UUID(key)) != key:
            raise ValueError("Invalid workspace")
        directory = self.base / owner
        if directory.resolve() != self.base.resolve() / owner:
            raise ValueError("Invalid owner path")
        return workspaces.directory(directory, key) / "documents"

    def submit(self, root, pipeline, actor, expected, updates, restored=None, trash_id=None):
        from .library import sources, revision
        job = uuid4().hex
        owner, space = identity(pipeline)
        directory = spool(root, job)
        directory.mkdir(mode=0o700)
        try:
            existing = sources(root)
            if revision(existing) != expected:
                raise HTTPException(409, "Files changed. Refresh first.")
            entries = []
            for target, source in updates.items():
                name = target.relative_to(root).as_posix()
                if source:
                    shutil.copyfile(source, directory / crypto.name_hash(root, target))
                entries.append(dict(name=name, before=digest(target), after=digest(source) if source else None))
            payload = json.dumps(dict(entries=entries, restored=restored.name if restored else None,
                                      trash=trash_id, actor=actor, owner=owner, workspace=space)).encode()
            ring = crypto.prepare(root)
            if self.accounts and not ring:
                raise ValueError("Hosted staging requires document encryption")
            if ring:
                payload = crypto.seal(payload, crypto.library_id(root, ring) + job.encode(), ring)
            (directory / "job").write_bytes(payload)
            self.queue.push(job, owner, space, actor)
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return {"id": job, "queued": True}

    def pipeline(self, row, root):
        from . import workspaces
        if self.local:
            return self.local
        from .api import configured_pipeline
        from . import organizations, teams
        actor, owner, key = row["actor"], row["owner"], row["workspace"]
        with self.accounts.connection() as db:
            db.execute("SELECT set_config('docgems.account',%s,true)", (actor,))
            profile = db.execute("SELECT * FROM docgems.profiles WHERE id=%s AND active", (UUID(actor),)).fetchone()
            if not profile or self.accounts.crypto.profile(profile)["email"] not in self.accounts.invited:
                raise HTTPException(403, "Inactive account")
        pipeline = configured_pipeline(root.parent, strategy="auto")
        pipeline.owner = self.base / owner
        pipeline.workspace = key
        if owner.startswith("org-"):
            teams.actor.set(actor)
            config, budget, kind = organizations.authorize(self.accounts, actor, key, True, "/v1/documents")
            pipeline.usage = organizations.SharedUsage(self.accounts, owner[4:], self.plan("", budget))
            pipeline.single_document = kind == "document"
        else:
            config = workspaces.settings(pipeline.owner, key)
            pipeline.usage = Usage(self.accounts, actor, self.plan(actor, profile["quota_settings"] or {}))
        workspaces.configure(pipeline, config)
        return pipeline

    def perform(self, row, root, folder):
        from . import workspaces
        from .library import sources, revision, apply_change
        from .document_storage import reclaim
        raw = (folder / "job").read_bytes()
        ring = crypto.keys()
        if ring:
            raw = crypto.unlock(raw, crypto.library_id(root, ring) + row["id"].encode(), ring)
        elif self.accounts:
            raise ValueError("Missing key")
        data = json.loads(raw)
        if any(row[k] != data[k] for k in ("actor", "owner", "workspace")):
            raise ValueError("Job identity changed")
        pipeline = self.pipeline(row, root)
        current = sources(root)
        updates = {}
        restored = None
        with TemporaryDirectory(dir=root, prefix=".upload-") as tmp:
            for item in data["entries"]:
                target = root / item["name"]
                if (not target.resolve().is_relative_to(root.resolve()) or target.is_symlink()
                        or target.resolve() != root.resolve() / item["name"]):
                    raise ValueError("Invalid destination")
                version = digest(target)
                if version != item["before"]:
                    if version == item["after"] and (folder / "publishing").exists():
                        continue
                    raise HTTPException(409, "Document changed")
                if item["after"] is None:
                    updates[target] = None
                    continue
                source = folder / crypto.name_hash(root, target)
                if source.is_symlink() or digest(source) != item["after"]:
                    raise ValueError("Staged content changed")
                updates[target] = Path(shutil.copyfile(source, Path(tmp) / source.name))
                if data["restored"]:
                    restored = next((v for v in catalog.versions(root, target) if v.name == data["restored"]), None)
                    if not restored:
                        raise HTTPException(409, "Version retired")
            if getattr(pipeline, "single_document", False) and len(set(current.values()) | set(updates)) > 1:
                raise HTTPException(409, "Single document workspace")
            if updates and all(updates.values()):
                usage = pipeline.usage if self.accounts else None
                other = workspaces.totals(pipeline.owner, root) if usage else None
                catalog.check_batch(root, list(current.values()), updates, usage, restored or data['trash'], other=other)

            last = 0
            def progress(phase, done, total):
                nonlocal last
                if time.monotonic() - last < .4 and done != total:
                    return
                last = time.monotonic()
                begin, weight = {"Reading files": (0, 10), "Embedding passages": (10, 85),
                                 "Publishing index": (95, 0)}[phase]
                percent = begin + weight * done // max(total, 1)
                if not self.queue.update(row, phase=phase, done=done, total=total, percent=percent):
                    raise RuntimeError("Claim expired")
            (folder / "publishing").touch()
            args = (root, pipeline, revision(current), updates, progress)
            if not current and not updates and data["entries"]:
                pipeline.store.clear()
                stats = dict(cleared=True, embedded=0, reused=0)
            elif self.accounts:
                stats = pipeline.usage.run(apply_change, *args, personal=True, restored=restored)
            else:
                stats = apply_change(*args, personal=False, restored=restored)
            if data["trash"]:
                try:
                    reclaim(root, data["trash"])
                except FileNotFoundError:
                    pass
            return stats

    def process(self, row, beat=None):
        from .notifications import document
        owner = self.base if self.local else self.base / row["owner"]
        lock = Writer(owner)
        if not lock.acquire():
            with self.queue.transaction(True) as execute:
                execute("""UPDATE jobs_table SET state='queued',attempts=attempts-1,due=?
                        WHERE id=? AND token=? AND state='running'""", (time.time()+1, row["id"], row["token"]))
            return
        done = Event()
        def heartbeat():
            while not done.wait(15):
                if beat:
                    beat.touch()
                if not self.queue.update(row):
                    break
        thread = Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            if not self.queue.update(row):
                return
            root = self.root(row)
            folder = spool(root, row["id"])
            stats = self.perform(row, root, folder)
            if self.queue.update(row, "complete", phase="Complete", percent=100, stats=stats):
                shutil.rmtree(folder, ignore_errors=True)
                document(self.accounts, row["actor"], True)
        except Exception as error:
            permanent = isinstance(error, (ValueError, FileNotFoundError, crypto.DocumentKeyError))
            code = getattr(error, "status_code", getattr(error, "status", 422 if permanent else 503))
            transient = code in (408, 429, 500, 502, 503, 504)
            if self.queue.failure(row, transient, code) and (not transient or row["attempts"] >= self.queue.limit):
                document(self.accounts, row["actor"], False)
        finally:
            done.set()
            thread.join()
            lock.release()

    @staticmethod
    def online():
        return sum(1 for p in Path(".rag/worker-locks").glob("*.beat")
                   if p.exists() and time.time()-p.stat().st_mtime < 60)

    def run(self):
        beat = Path(".rag/worker-locks") / (uuid4().hex + ".beat")
        beat.parent.mkdir(parents=True, exist_ok=True)
        last = 0
        while not self.closed.is_set():
            try:
                if time.monotonic() - last > 3600 or not last:
                    self.queue.prune()
                    last = time.monotonic()
                row = self.queue.claim()
                if not beat.exists() or time.time()-beat.stat().st_mtime > 10:
                    beat.touch()
                if row:
                    self.process(row, beat)
                    continue
            except Exception:
                logging.getLogger(__name__).warning("Index worker unavailable. Check queue migration and storage.")
                self.closed.wait(5)
            self.closed.wait(1)
        beat.unlink(missing_ok=True)

    def start(self, count):
        self.queue.history()
        for index in range(count):
            worker = Thread(target=self.run, name=f"docgems-index-{index}", daemon=False)
            worker.start()
            self.threads.append(worker)

    def stop(self):
        self.closed.set()
        for thread in self.threads:
            thread.join()


def main():
    from .server import configure
    from .google_login import GoogleLogin
    from .api import ACCOUNT_ROOT
    import signal
    if configure() == "development" or not enabled():
        raise ValueError("Dedicated service requires hosted queue mode")
    workers = Workers(GoogleLogin().accounts, ACCOUNT_ROOT)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: workers.closed.set())
    workers.start(setting("INDEX_WORKERS", 2, 1, 16))
    workers.closed.wait()
    workers.stop()


if __name__ == "__main__":
    main()
