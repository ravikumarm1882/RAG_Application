"""Document management. Source changes are rolled back on index failure."""

import os
import shutil
from tempfile import TemporaryDirectory
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from threading import Lock, Thread
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .pipeline import FORMATS, documents
from .usage import storage


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["delete", "index"]
    revision: str
    name: str = ""


def sources(root):
    if not root.exists():
        return {}
    return {path.relative_to(root).as_posix(): path for path in documents(root)}


def revision(files):
    digest = sha256()
    for name, path in files.items():
        info = path.stat()
        digest.update(repr((name, info.st_size, info.st_mtime_ns)).encode())
    return digest.hexdigest()


def inventory(root, pipeline):
    files = sources(root)
    generation, points = pipeline.store.snapshot(with_vectors=False)
    counts = Counter(p.payload["file"] for p in points)
    return {
        "revision": revision(files),
        "indexed": pipeline.store.manifest.stat().st_mtime if generation else None,
        "chunks": len(points),
        "documents": [{"name": name, "present": name in files, "chunks": counts[name]}
                      for name in sorted(set(files) | set(counts))],
    }


def upload_target(root, name):
    if (not name or name.startswith((".", " ")) or name.rstrip(" .") != name
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9\u00b9\u00b2\u00b3]",
                            name.split(".")[0].rstrip(), re.I)
            or Path(name).suffix.lower() not in FORMATS):
        raise HTTPException(422, "Use a simple MD, TXT, CSV, PDF or DOCX filename.")
    path = root / name
    if path.is_symlink() or path.resolve().parent != root.resolve() or (path.exists() and not path.is_file()):
        raise HTTPException(422, "Invalid destination.")
    return path


def upload_limits():
    def positive(name, default):
        raw = os.getenv(name, str(default)).strip()
        if not raw.isdecimal() or int(raw) < 1:
            raise ValueError(f"{name} must be a positive integer.")
        return int(raw)

    return {"file": positive("MAX_FILE_SIZE_MB", 50) * 1024**2,
            "batch": positive("MAX_UPLOAD_SIZE_MB", 200) * 1024**2,
            "files": positive("MAX_UPLOAD_FILES", 50)}


def stage(root, directory, parts, limits):
    updates = {}
    total = 0
    for field, part in parts:
        if field != "files" or not isinstance(part, UploadFile):
            raise HTTPException(422, "Send files only.")
        target = upload_target(root, part.filename)
        if not part.size or target in updates:
            raise HTTPException(422, "Empty or duplicate document.")
        total += part.size
        if part.size > limits["file"] or total > limits["batch"]:
            raise HTTPException(413, "File or batch exceeds the configured upload limit.")
        path = Path(directory) / uuid4().hex
        with path.open("xb") as out:
            shutil.copyfileobj(part.file, out, length=1024**2)
        updates[target] = path
    if not updates:
        raise HTTPException(422, "Choose files first.")
    return updates


def apply_change(root, pipeline, expected, updates, progress, *, personal):
    current = sources(root)
    if expected != revision(current):
        raise HTTPException(409, "Files changed. Refresh the list and try again.")
    root.mkdir(parents=True, exist_ok=True)
    backups = {}
    try:
        for target, content in updates.items():
            if target.exists() and target not in current.values():
                raise HTTPException(409, "Refresh the document list before replacing this file.")
            backup = None
            if target.exists():
                backup = target.with_name("." + uuid4().hex + ".bak")
                target.replace(backup)
            backups[target] = backup
            if content is not None:
                content.replace(target)
                if target.suffix.lower() in {".md", ".txt", ".csv"}:
                    with target.open(encoding="utf-8-sig") as source:
                        readable = False
                        while block := source.read(65536):
                            if "\x00" in block:
                                raise ValueError("Invalid text file.")
                            readable |= bool(block.strip())
                        if not readable:
                            raise ValueError("Empty text file.")
        if sources(root):
            pipeline.index(root, progress=progress)
            stats = pipeline.last_index_stats
        elif personal and updates:
            pipeline.store.clear()
            pipeline._graph_cache = None
            stats = dict(embedded=0, reused=0, unchanged=False, cleared=True)
        else:
            raise HTTPException(409, "Keep at least one document. Upload a replacement first.")
    except Exception as error:
        for path, backup in backups.items():
            if backup:
                backup.replace(path)
            else:
                path.unlink(missing_ok=True)
        if isinstance(error, ValueError):
            raise HTTPException(422, "Check the documents for readable text and valid formats.") from error
        raise
    for backup in backups.values():
        if backup:
            backup.unlink()
    return stats


class Library:
    def __init__(self, root):
        self.root = root
        self.writer = Lock()
        self.latest = {}

    def acquire(self):
        if not self.writer.acquire(blocking=False):
            raise HTTPException(409, "Document operation in progress. Try again shortly.")
        return self.root


def register_library(app, local_root, access, job_access, execute, limits):
    libraries = {}
    app.state.libraries = libraries

    def library(pipeline):
        # Resolved only from the authenticated pipeline, never a request parameter.
        if pipeline not in libraries:
            libraries[pipeline] = Library(local_root or pipeline.index_path / "documents")
        return libraries[pipeline]

    def start(pipeline, expected, updates, temporary=None):
        state = library(pipeline)
        job = {"id": uuid4().hex, "state": "running", "phase": "Preparing index", "percent": 0}
        state.latest = job

        def progress(phase, done, total):
            # Reserve the final step for writing and swapping the database.
            begin, weight = {"Reading files": (0, 10), "Embedding passages": (10, 85),
                             "Publishing index": (95, 0)}[phase]
            job.update(phase=phase, done=done, total=total, percent=begin + weight * done // total)

        def worker():
            try:
                args = (state.root, pipeline, expected, updates, progress)
                if local_root is None:
                    stats = pipeline.usage.run(apply_change, *args, personal=True)
                else:
                    stats = apply_change(*args, personal=False)
                result = dict(state="complete", stats=stats, percent=100, phase="Complete")
            except HTTPException as error:
                result = dict(state="failed", detail=error.detail, code=error.status_code)
            except Exception:
                result = dict(state="failed", code=503,
                              detail="Indexing failed. Check the documents, provider and disk space.")
            finally:
                try:
                    if temporary:
                        temporary.cleanup()
                finally:
                    state.writer.release()
                    job.update(result)

        Thread(target=worker, name="document-index", daemon=False).start()
        return {"id": job["id"]}

    if local_root is None:
        @app.get("/v1/usage")
        async def usage(pipeline=Depends(job_access)):
            state = library(pipeline)
            def snapshot():
                root = state.acquire()
                try:
                    return storage(sources(root).values())
                finally:
                    state.writer.release()

            totals = await execute(snapshot)
            return await execute(pipeline.usage.dashboard, totals)

    @app.get("/v1/documents/job")
    async def status(pipeline=Depends(job_access)):
        return library(pipeline).latest.copy()

    @app.get("/v1/documents")
    async def listing(check: bool = False, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        try:
            if check:
                return await execute(lambda: {"revision": revision(sources(root))})
            return {**await execute(inventory, root, pipeline), "limits": limits}
        finally:
            state.writer.release()

    @app.post("/v1/documents", status_code=202)
    async def modify(change: Change, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        try:
            updates = {}
            if change.action == "delete":
                files = await run_in_threadpool(sources, root)
                if change.name not in files:
                    raise HTTPException(404, "Document not found.")
                updates[files[change.name]] = None
            return start(pipeline, change.revision, updates)
        except BaseException:
            state.writer.release()
            raise

    @app.post("/v1/documents/upload", status_code=202)
    async def upload(request: Request, revision: str, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        temporary = None
        try:
            # Starlette parses the incoming stream into spooled temporary files.
            # Move ownership to our own staging directory before the form closes.
            async with request.form(max_files=limits["files"], max_fields=0) as form:
                root.mkdir(parents=True, exist_ok=True)
                temporary = TemporaryDirectory(dir=root, prefix=".upload-")
                updates = await run_in_threadpool(stage, root, temporary.name, form.multi_items(), limits)
            if local_root is None:
                await run_in_threadpool(lambda: pipeline.usage.check_upload(sources(root).values(), updates))
            return start(pipeline, revision, updates, temporary)
        except BaseException:
            state.writer.release()
            if temporary:
                temporary.cleanup()
            raise
