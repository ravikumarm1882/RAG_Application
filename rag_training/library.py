"""Document management. Source changes are rolled back on index failure."""

import os
from tempfile import TemporaryDirectory
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from threading import Lock, Thread
from typing import Literal
from uuid import uuid4

from fastapi import Query, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .document_crypto import binary, logical_size, prepare, stage_file, text_stream
from . import catalog, model_management, document_storage
from .index_worker import identity, Writer, spool
import shutil
from .media import fingerprint, pdf_preview, image_preview
from .formats import IMAGES
from .productivity import TOOLS, labels as automatic_labels
from .intelligence import Analysis, analyze, overview, validate_request
from .pipeline import FORMATS, documents, read_document


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["delete", "index", "restore", "undelete", "purge"]
    version: str = ""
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


def inventory(root, pipeline, search="", compact=False, page_size=None, offset=0,
              folder="", category="", sort="name", doc_id=""):
    files = sources(root)
    store = pipeline.store
    query = search.strip().casefold()
    generation = store.generation()
    cached = getattr(store, "_library_metadata", None)
    matches = set()
    points = None
    if not query and generation and cached and cached[0] == generation and (store.path / generation).is_dir():
        _, counts, summaries, chunks = cached
    else:
        generation, points = store.snapshot(with_vectors=False)
        counts = Counter(p.payload["file"] for p in points)
        chunks = len(points)
        if query:
            matches = {p.payload["file"] for p in points if query in p.payload["text"].casefold()}
        summaries = cached[2] if cached and cached[0] == generation else {}
        # Never share metadata between pipeline stores. Read labels and source state fresh.
        store._library_metadata = (generation, counts, summaries, chunks) if generation and chunks else None
    auto = getattr(store, "_auto_labels", (None, {}))
    if points is not None and (not generation or auto[0] != generation):
        excerpts = {}
        for point in points:
            p = point.payload
            if len(excerpts.get(p["file"], "")) < 6000:
                excerpts[p["file"]] = (excerpts.get(p["file"], "") + " " + p["text"])[:6000]
        inferred = {}
        for name, excerpt in excerpts.items():
            kind, tags = automatic_labels(excerpt)
            inferred[name] = dict(category=kind, tags=", ".join(tags), folder="")
        auto = (generation, inferred)
        store._auto_labels = auto if generation and store.cache_size else (None, {})
    def effective(name, saved):
        return saved or auto[1].get(name, {})
    names = sorted(set(files) | set(counts))
    extra = {}
    if page_size:
        options = {k: set() for k in ("folder", "category")}
        selected = []
        for name in names:
            labels = effective(name, catalog.labels(root, files[name])) if name in files else {}
            for k in options:
                if labels.get(k):
                    options[k].add(labels[k])
            if folder and labels.get("folder") != folder or category and labels.get("category") != category:
                continue
            if doc_id and sha256(name.encode()).hexdigest() != doc_id:
                continue
            if query and name not in matches and not any(query in f.casefold() for f in (name, *labels.values())):
                continue
            selected.append(name)
        if sort != "name":
            def value(name):
                if name not in files:
                    return -1
                return files[name].stat().st_mtime if sort == "modified" else logical_size(files[name])
            selected.sort(key=value, reverse=True)
        extra = dict(total=len(selected), indexed_count=len(counts), source_count=len(files),
                     facets={k: sorted(v) for k, v in options.items()})
        names = selected[offset:offset + page_size]
        query = ""
    missing = set() if compact else (set(names) & counts.keys()) - summaries.keys()
    if missing:
        if points is None:
            current, points = store.snapshot(with_vectors=False)
            if current != generation:
                raise HTTPException(409,"Index changed. Refresh documents.")
        parts = {n:[] for n in missing}
        for point in points:
            payload = point.payload
            if payload["file"] in parts:
                parts[payload["file"]].append(payload)
        summaries.update({n:overview(items) for n,items in parts.items()})
    rows = []
    for name in names:
        info = {}
        if name in files:
            info = ({"size": logical_size(files[name])} if compact else catalog.describe(root, files[name]))
        if name in files:
            if not compact:
                info["automatic"] = not info["labels"] and name in auto[1]
                info["labels"] = effective(name, info["labels"])
            info["modified"] = files[name].stat().st_mtime
        fields = [name, *info.get("labels", {}).values()]
        if not query or name in matches or any(query in field.casefold() for field in fields):
            rows.append(dict(name=name, id=sha256(name.encode()).hexdigest(), present=name in files, chunks=counts[name],
                             summary="" if compact else summaries.get(name, ""), **info))
    # Retain at most the configured number of quick summaries per store.
    while len(summaries)>store.cache_size:
        summaries.pop(next(iter(summaries)))
    if not store.cache_size:
        store._library_metadata = None
    return {
        "revision": revision(files),
        "indexed": pipeline.store.manifest.stat().st_mtime if generation else None,
        "chunks": chunks,
        "vision": bool(model_management.configured(True)),
        "documents": rows, **extra,
    }


def upload_target(root, name):
    if (not name or name.startswith((".", " ")) or name.rstrip(" .") != name
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9\u00b9\u00b2\u00b3]",
                            name.split(".")[0].rstrip(), re.I)
            or Path(name).suffix.lower() not in FORMATS):
        raise HTTPException(422, "Use a simple filename and a supported document or image format.")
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
    ring = prepare(root)
    # Bind the ciphertext to the on-disk spelling on case-insensitive filesystems.
    originals = {path: path for path in sources(root).values()}
    updates = {}
    total = 0
    for field, part in parts:
        if field != "files" or not isinstance(part, UploadFile):
            raise HTTPException(422, "Send files only.")
        target = upload_target(root, part.filename)
        target = originals.get(target, target)
        if not part.size or target in updates:
            raise HTTPException(422, "Empty or duplicate document.")
        total += part.size
        if part.size > limits["file"] or total > limits["batch"]:
            raise HTTPException(413, "File or batch exceeds the configured upload limit.")
        updates[target] = stage_file(root, target, Path(directory), part.file, ring)
    if not updates:
        raise HTTPException(422, "Choose files first.")
    return updates


def stage_restore(root, target, directory, old):
    ring = prepare(root)
    with binary(old) as source:
        return stage_file(root, target, directory, source, ring)


def apply_change(root, pipeline, expected, updates, progress, *, personal, restored=None):
    current = sources(root)
    if expected != revision(current):
        raise HTTPException(409, "Files changed. Refresh the list and try again.")
    root.mkdir(parents=True, exist_ok=True)
    backups = {}
    recycled = []
    try:
        if document_storage.enabled() and updates:
            objects = document_storage.Objects()
            for target, content in updates.items():
                if content:
                    objects.put(root, target, content)
        for target, content in updates.items():
            if target.exists() and target not in current.values():
                raise HTTPException(409, "Refresh the document list before replacing this file.")
            backup = None
            if target.exists():
                backup = catalog.backup_path(root, target)
                target.replace(backup)
            backups[target] = backup
            if backup and content is None and document_storage.days("TRASH"):
                recycled.append(document_storage.recycle(root, target, backup))
            if content is not None:
                content.replace(target)
                if target.suffix.lower() in {".md", ".txt", ".csv"}:
                    with text_stream(target) as source:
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
        for item in recycled:
            document_storage.reclaim(root, item)
        for path, backup in backups.items():
            if backup:
                backup.replace(path)
            else:
                path.unlink(missing_ok=True)
        if isinstance(error, ValueError):
            raise HTTPException(422, "Check the documents for readable text and valid formats.") from error
        raise
    for target in backups:
        catalog.finalize(root, target, updates[target] is None, restored)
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
    from .workspaces import totals as workspace_totals

    workers = getattr(app.state, "workers", None)
    libraries = {}
    app.state.libraries = libraries

    def library(pipeline):
        # Resolved only from the authenticated pipeline, never a request parameter.
        if pipeline not in libraries:
            libraries[pipeline] = Library(local_root or pipeline.index_path / "documents")
            if workers and local_root is not None:
                libraries[pipeline].writer = Writer(local_root)
            if local_root is None:
                libraries[pipeline].writer = pipeline.workspace_lock
        return libraries[pipeline]

    async def start(request, pipeline, expected, updates, temporary=None, restored=None, trash_id=None, intake=False):
        state = library(pipeline)
        actor = str(getattr(request.state, "library_uid", "local"))
        if workers:
            result = await run_in_threadpool(workers.submit, state.root, pipeline, actor, expected,
                                             updates, restored, trash_id)
            if temporary:
                temporary.cleanup()
            if not intake:
                state.writer.release()
            return result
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
                    stats = pipeline.usage.run(apply_change, *args, personal=True, restored=restored)
                else:
                    stats = apply_change(*args, personal=False, restored=restored)
                if trash_id:
                    document_storage.reclaim(state.root, trash_id)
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
                    from .notifications import document
                    document(getattr(app.state, "notification_accounts", None), actor, result["state"] == "complete")

        Thread(target=worker, name="document-index", daemon=False).start()
        return {"id": job["id"]}

    if local_root is None:
        @app.get("/v1/usage")
        async def usage(pipeline=Depends(job_access)):
            state = library(pipeline)
            def snapshot():
                root = state.acquire()
                try:
                    return workspace_totals(pipeline.owner)
                finally:
                    state.writer.release()

            totals = await execute(snapshot)
            return await execute(pipeline.usage.dashboard, totals)

    @app.post("/v1/documents/labels")
    async def labels(change: catalog.Labels, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        try:
            files = await run_in_threadpool(sources, root)
            if change.name not in files:
                raise HTTPException(404, "Document not found.")
            return await execute(catalog.organize, root, files[change.name], change)
        finally:
            state.writer.release()

    @app.get("/v1/documents/download")
    async def download(name: str, pipeline=Depends(access)):
        from fastapi.responses import Response
        from urllib.parse import quote
        state = library(pipeline)
        root = state.acquire()
        def read():
            path = sources(root).get(name)
            if path is None:
                raise HTTPException(404, "Document unavailable.")
            with (document_storage.Objects().read(root, path) if document_storage.enabled() else binary(path)) as stream:
                return Response(stream.read(), media_type="application/octet-stream", headers={
                    "Cache-Control":"private, no-store", "Content-Disposition":"attachment; filename*=UTF-8''"+quote(name,safe="")})
        try:
            return await execute(read)
        finally:
            state.writer.release()

    @app.get("/v1/documents/preview")
    async def preview(name: str, page: int = 1, source_hash: str = "", version: str = "", pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()

        def read():
            path = sources(root).get(name)
            if not path:
                raise HTTPException(404, "Document no longer available.")
            if version:
                path = next((v for v in catalog.versions(root, path) if v.name == version), None)
                if path is None:
                    raise HTTPException(404, "Version not found.")
            elif source_hash and fingerprint(path) != source_hash:
                path = next((v for v in catalog.versions(root, path) if fingerprint(v) == source_hash), None)
                if not path:
                    raise HTTPException(404, "The cited version is no longer available.")
            try:
                if Path(name).suffix.lower() in IMAGES:
                    if page != 1:
                        raise ValueError()
                    return image_preview(path)
                if name.lower().endswith(".pdf"):
                    return pdf_preview(path, page)
                text = read_document(path, suffix=Path(name).suffix.lower())
                pages = max(1, (len(text) + 7999) // 8000)
                if not 1 <= page <= pages:
                    raise ValueError()
                return dict(text=text[(page-1)*8000:page*8000], pages=pages)
            except Exception:
                raise HTTPException(422, "Cannot preview this page.") from None

        try:
            return await execute(read)
        finally:
            state.writer.release()

    @app.post("/v1/documents/analyze")
    async def analysis(query: Analysis, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        try:
            files = await run_in_threadpool(sources, root)
            if len(set(query.files)) != len(query.files) or not set(query.files) <= files.keys():
                raise HTTPException(422, "Choose distinct documents from this workspace.")
            paths = {name: files[name] for name in query.files}
            validate_request(query, paths)
            previous = None
            if query.task == "changes":
                versions = await run_in_threadpool(catalog.versions, root, paths[query.files[0]])
                previous = next((v for v in versions if v.name == query.version), None)
                if previous is None:
                    raise HTTPException(404, "Version not found.")
            if query.task in TOOLS or query.task == "tables":
                def local_analysis():
                    result = analyze(pipeline, query, paths, previous)
                    if query.export_format:
                        from .productivity_export import attachment
                        return attachment(result, query)
                    return result
                return await execute(local_analysis)
            if local_root is None:
                return await execute(pipeline.usage.run, analyze, pipeline, query, paths, previous, question=True)
            return await execute(analyze, pipeline, query, paths, previous)
        finally:
            state.writer.release()

    @app.get("/v1/documents/job")
    async def status(id: str | None = None, pipeline=Depends(job_access)):
        if workers:
            rows = await run_in_threadpool(workers.queue.history, *identity(pipeline), id)
            return rows[0] if rows else {}
        return library(pipeline).latest.copy()

    @app.get("/v1/documents/activity")
    async def activity(pipeline=Depends(job_access)):
        state = library(pipeline)
        jobs = await run_in_threadpool(workers.queue.history, *identity(pipeline)) if workers else []
        return {"jobs": jobs, "trash": await run_in_threadpool(lambda: list(document_storage.trash(state.root))),
                "retention": document_storage.days("TRASH"), "queue": bool(workers)}

    @app.post("/v1/documents/jobs/{job}/{action}")
    async def control(job: str, action: Literal["cancel", "retry"], pipeline=Depends(access)):
        if not workers:
            raise HTTPException(409, "Queue disabled.")
        row = await run_in_threadpool(workers.queue.change, job, action, *identity(pipeline))
        if action == "cancel":
            shutil.rmtree(spool(library(pipeline).root, row["id"]), ignore_errors=True)
        return {"id": job}

    @app.get("/v1/documents")
    async def listing(check: bool = False, search: str = "", initial: bool = False,
                      count_only: bool = False, compact: bool = False,
                      page_size: int | None = Query(None, ge=1, le=100), offset: int = Query(0, ge=0),
                      folder: str = "", category: str = "", sort: Literal["name","modified","size"] = "name",
                      doc_id: str = "", pipeline=Depends(access)):
        state = library(pipeline)
        if workers and initial:
            latest = await status(None, pipeline)
            if latest.get("state") in ("queued", "retry", "running"):
                return {"job": latest}
        if (initial or count_only) and state.latest.get("state") == "running":
            return {"job": state.latest.copy()}
        root = state.acquire()
        try:
            if count_only:
                return await execute(lambda: {"count": len(sources(root))})
            if check:
                return await execute(lambda: {"revision": revision(sources(root))})
            listing = {**await execute(inventory, root, pipeline, search, compact and not search,
                                       page_size, offset, folder, category, sort, doc_id), "limits": limits,
                       "storage": {"queue": bool(workers), "trash": document_storage.days("TRASH")}}
            if initial:
                listing["job"] = state.latest.copy()
            return listing
        finally:
            state.writer.release()

    @app.post("/v1/documents", status_code=202)
    async def modify(request: Request, change: Change, pipeline=Depends(access)):
        state = library(pipeline)
        root = state.acquire()
        try:
            updates = {}
            if change.action == "purge":
                if not any(x["id"] == change.version for x in document_storage.trash(root)):
                    raise HTTPException(404, "Item unavailable.")
                document_storage.reclaim(root, change.version)
                state.writer.release()
                return {"purged": True}
            if change.action == "undelete":
                tmp = TemporaryDirectory(dir=root, prefix=".upload-")
                try:
                    path, staged = await run_in_threadpool(document_storage.undelete, root, change.version, Path(tmp.name))
                    if getattr(pipeline, "single_document", False) and sources(root):
                        raise HTTPException(409, "This restricted library holds one document.")
                    usage = pipeline.usage if local_root is None else None
                    other = workspace_totals(pipeline.owner, root) if usage else None
                    catalog.check_batch(root, list(sources(root).values()), {path: staged}, usage, change.version, other=other)
                    return await start(request, pipeline, change.revision, {path: staged}, tmp, trash_id=change.version)
                except BaseException:
                    tmp.cleanup()
                    raise
            if change.action in ("delete", "restore"):
                files = await run_in_threadpool(sources, root)
                if change.name not in files:
                    raise HTTPException(404, "Document not found.")
                path = files[change.name]
                if change.action == "restore":
                    old = next((v for v in catalog.versions(root, path) if v.name == change.version), None)
                    if not old:
                        raise HTTPException(404, "Version not found.")
                    tmp = TemporaryDirectory(dir=root, prefix=".upload-")
                    try:
                        updates[path] = await run_in_threadpool(stage_restore, root, path, Path(tmp.name), old)
                        await run_in_threadpool(catalog.check_batch, root, list(files.values()), updates, None, old)
                        return await start(request, pipeline, change.revision, updates, tmp, old)
                    except BaseException:
                        tmp.cleanup()
                        raise
                updates[path] = None
            return await start(request, pipeline, change.revision, updates)
        except BaseException:
            state.writer.release()
            raise

    @app.post("/v1/documents/upload", status_code=202)
    async def upload(request: Request, revision: str, pipeline=Depends(access), checksum: str = '', offset: int = 0, length: int = 0):
        state = library(pipeline)
        root = state.root if workers else state.acquire()
        temporary = None
        try:
            # Starlette parses the incoming stream into spooled temporary files.
            # Move ownership to our own staging directory before the form closes.
            async with request.form(max_files=limits["files"], max_fields=0) as form:
                root.mkdir(parents=True, exist_ok=True)
                parts = form.multi_items()
                if checksum:
                    if not workers:
                        raise HTTPException(409, "Resumable uploads disabled.")
                    from .transfers import receive
                    parts = await run_in_threadpool(receive, root, getattr(request.state, "library_uid", "local"),
                                                    parts, limits, checksum, offset, length)
                    if isinstance(parts, dict):
                        return parts
                temporary = TemporaryDirectory(dir=root, prefix=".upload-")
                updates = await run_in_threadpool(stage, root, temporary.name, parts, limits)
            usage = pipeline.usage if local_root is None else None
            def validate():
                files = list(sources(root).values())
                if getattr(pipeline,"single_document",False) and len(set(files)|set(updates))>1:
                    raise HTTPException(409,"This restricted library holds one document.")
                others = workspace_totals(pipeline.owner, root) if usage else None
                catalog.check_batch(root, files, updates, usage, other=others)

            await run_in_threadpool(validate)
            return await start(request, pipeline, revision, updates, temporary, intake=bool(workers))
        except BaseException:
            if not workers:
                state.writer.release()
            if temporary:
                temporary.cleanup()
            raise
