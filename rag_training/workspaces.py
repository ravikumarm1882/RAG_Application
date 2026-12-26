"""Account-local libraries. The original account directory is the default workspace."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from fastapi import Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile

from .document_crypto import logical_size, prepare, stage_file, export_file
from . import catalog
from .library import sources, upload_target


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    instructions: str = Field(default="", max_length=1500)
    chunk_size: int = Field(default=1400, ge=300, le=3000, strict=True)
    top_k: int = Field(default=6, ge=1, le=12, strict=True)


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, le=1)
    settings: Settings
    files: list[catalog.Labels]


class Search(BaseModel):
    question: str = Field(min_length=1, max_length=500)


def selected(request):
    key = request.headers.get("x-docgems-workspace", "default")
    if key != "default":
        try:
            identifier = key.removeprefix("org-")
            if key.startswith("org-") and "." in identifier:
                identifier, child = identifier.split(".",1)
                if str(UUID(child)) != child:
                    raise ValueError
            if str(UUID(identifier)) != identifier:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Invalid workspace ID.") from None
    return key


def directory(owner, key):
    path = owner if key == "default" else owner / "workspaces" / key
    for child in (path, path / "documents", path / "workspace.json"):
        if child.resolve() != owner.resolve() / child.relative_to(owner):
            raise HTTPException(503, "Workspace storage unavailable.")
    return path


def settings(owner, key):
    file = directory(owner, key) / "workspace.json"
    if not file.is_file():
        if key == "default":
            return Settings(name="Default")
        raise HTTPException(404, "Workspace not found.")
    try:
        return Settings.model_validate_json(file.read_bytes())
    except (OSError, ValidationError):
        raise HTTPException(503, "Cannot read workspace settings.") from None


def collection(owner):
    result = {"default": settings(owner, "default")}
    parent = owner / "workspaces"
    if parent.resolve() != owner.resolve() / "workspaces":
        raise HTTPException(503, "Workspace storage unavailable.")
    for child in sorted(parent.glob("*")):
        try:
            key = str(UUID(child.name))
        except ValueError:
            continue
        if key == child.name and child.is_dir():
            result[key] = Settings(name="Team") if owner.name.startswith("org-") else settings(owner, key)
    return result


def totals(owner, exclude=None):
    counts = dict(storage=0, archived=0, documents=0)
    for key in collection(owner):
        root = directory(owner, key) / "documents"
        if root == exclude:
            continue
        for field, value in catalog.storage_totals(root, sources(root).values()).items():
            counts[field] += value
    return counts


def save(path, change):
    path.mkdir(parents=True, exist_ok=True)
    temp = path / (uuid4().hex + ".tmp")
    temp.write_text(change.model_dump_json(), encoding="utf-8")
    temp.replace(path / "workspace.json")


def configure(pipeline, change):
    pipeline.top_k = change.top_k
    pipeline.chunk_size = change.chunk_size
    pipeline.instructions = change.instructions


@contextmanager
def locked(pipeline):
    if not pipeline.workspace_lock.acquire(blocking=False):
        raise HTTPException(409, "Wait for the current library operation to finish.")
    try:
        yield
    finally:
        pipeline.workspace_lock.release()


def check_name(owner, change, current=None):
    if any(k != current and v.name.casefold() == change.name.casefold()
           for k, v in collection(owner).items()):
        raise HTTPException(409, "That workspace name is already in use.")


def package(pipeline, limits):
    stream = TemporaryFile()
    try:
        with locked(pipeline), ZipFile(stream, "w") as archive:
            root = pipeline.index_path / "documents"
            files = sources(root)
            if len(files) > limits["files"] or sum(logical_size(p) for p in files.values()) > limits["batch"]:
                raise HTTPException(413, "Workspace exceeds the portable upload limits. Use the account export.")
            entries = []
            for name, file in files.items():
                upload_target(root, name)
                if logical_size(file) > limits["file"]:
                    raise HTTPException(413, "A file exceeds the portable upload limit.")
                entries.append(catalog.Labels(name=name, **catalog.labels(root, file)))
                export_file(archive, file, f"files/{len(entries)}")
            manifest = Bundle(version=1, settings=settings(pipeline.owner, pipeline.workspace), files=entries)
            metadata = manifest.model_dump_json().encode()
            if len(metadata) > 1024**2:
                raise HTTPException(413, "Metadata exceeds the portable transfer limit.")
            archive.writestr("workspace.json", metadata)
        stream.seek(0)
        return StreamingResponse(iter(lambda: stream.read(65536), b""), media_type="application/zip",
                                 headers={"Content-Disposition": 'attachment; filename="workspace.zip"'},
                                 background=BackgroundTask(stream.close))
    except BaseException:
        stream.close()
        raise


def unpack(stream, root, limits, pipeline):
    root.mkdir()
    ring = prepare(root)
    staging = root / ".upload-import"
    staging.mkdir()
    with ZipFile(stream) as archive:
        entries = archive.infolist()
        if len(entries) > limits["files"] + 1 or any(
                item.compress_type != ZIP_STORED or item.flag_bits & 1 or item.file_size != item.compress_size
                for item in entries):
            raise HTTPException(422, "Choose a DocGems workspace ZIP.")
        if archive.getinfo("workspace.json").file_size > 1024**2:
            raise HTTPException(413, "Workspace metadata is too large.")
        manifest = Bundle.model_validate_json(archive.read("workspace.json"))
        expected = {"workspace.json"} | {f"files/{i+1}" for i in range(len(manifest.files))}
        if len(entries) != len(expected) or set(archive.namelist()) != expected:
            raise HTTPException(422, "Invalid workspace contents.")
        updates = {}
        size = 0
        for i, labels in enumerate(manifest.files, 1):
            item = archive.getinfo(f"files/{i}")
            target = upload_target(root, labels.name)
            size += item.file_size
            if not item.file_size or item.file_size > limits["file"] or size > limits["batch"]:
                raise HTTPException(413, "Invalid document size or upload limit exceeded.")
            if target in updates:
                raise HTTPException(422, "Duplicate filename.")
            with archive.open(item) as source:
                updates[target] = stage_file(root, target, staging, source, ring)
        catalog.check_batch(root, [], updates, pipeline.usage, other=totals(pipeline.owner))
        for labels, (target, staged) in zip(manifest.files, updates.items(), strict=True):
            staged.rename(target)
            catalog.organize(root, target, labels)
        staging.rmdir()
        return manifest.settings


def register(app, access, job_access, execute, limits, factory):
    @app.get("/v1/workspaces")
    async def listing(pipeline=Depends(job_access)):
        items = await execute(collection, pipeline.owner)
        return [{"id": key, **value.model_dump()} for key, value in items.items()]

    @app.post("/v1/workspaces", status_code=201)
    def create(change: Settings, pipeline=Depends(access)):
        with locked(pipeline):
            check_name(pipeline.owner, change)
            key = str(uuid4())
            path = directory(pipeline.owner, key)
            pipeline.owner.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=pipeline.owner, prefix=".creating-") as temp:
                staged = Path(temp) / "new"
                save(staged, change)
                path.parent.mkdir(exist_ok=True)
                staged.rename(path)
            return {"id": key}

    @app.post("/v1/workspaces/settings")
    def update(change: Settings, pipeline=Depends(access)):
        with locked(pipeline):
            check_name(pipeline.owner, change, pipeline.workspace)
            changed = change.chunk_size != pipeline.chunk_size
            save(pipeline.index_path, change)
            configure(pipeline, change)
            return {"reindex": changed and pipeline.store.manifest.is_file()}

    @app.post("/v1/workspaces/search")
    async def search(query: Search, pipeline=Depends(access)):
        def find():
            matches = []
            with locked(pipeline):
                for key, config in collection(pipeline.owner).items():
                    path = directory(pipeline.owner, key)
                    if not (path / "active.json").is_file():
                        continue
                    rag = factory(path, strategy="standard")
                    configure(rag, config)
                    hits = rag.retrieve(query.question, mode="bm25")
                    if hits:
                        matches.append(dict(id=key, name=config.name, passages=[
                            {k: p[k] for k in ("file", "text", "start", "end", "page") if k in p}
                            for p in hits]))
            return matches
        if not query.question.strip():
            raise HTTPException(422, "Enter a search phrase.")
        return await execute(pipeline.usage.run, find, question=True)

    @app.get("/v1/workspaces/export")
    async def export(pipeline=Depends(access)):
        return await execute(package, pipeline, limits)

    @app.post("/v1/workspaces/import", status_code=201)
    async def restore(request: Request, pipeline=Depends(access)):
        def load(stream):
            pipeline.owner.mkdir(parents=True, exist_ok=True)
            with locked(pipeline), TemporaryDirectory(dir=pipeline.owner, prefix=".import-") as temp:
                staged = Path(temp) / "new"
                staged.mkdir()
                try:
                    change = unpack(stream, staged / "documents", limits, pipeline)
                except (BadZipFile, KeyError, ValidationError, UnicodeError, NotImplementedError):
                    raise HTTPException(422, "Invalid DocGems workspace ZIP.") from None
                names = {v.name.casefold() for v in collection(pipeline.owner).values()}
                original = change.name
                counter = 1
                while change.name.casefold() in names:
                    change.name = original[:65] + f" (copy {counter})"
                    counter += 1
                save(staged, change)
                key = str(uuid4())
                target = directory(pipeline.owner, key)
                rag = None
                if sources(staged / "documents"):
                    from . import document_storage
                    if document_storage.enabled():
                        document_storage.reconcile(staged / "documents", document_storage.Objects(), set(), True)
                    rag = factory(staged, strategy="auto", cloud_identity=target)
                    configure(rag, change)
                    pipeline.usage.run(rag.index, staged / "documents")
                try:
                    target.parent.mkdir(exist_ok=True)
                    staged.rename(target)
                except OSError:
                    if rag and rag.store.cloud:
                        try:
                            rag.store.clear()
                        except RuntimeError:
                            from .vector_migrate import retain_import
                            retain_import(target,rag.store._active())
                            raise
                    raise
                return {"id": key}

        async with request.form(max_files=1, max_fields=0) as form:
            part = form.get("workspace")
            if not isinstance(part, UploadFile):
                raise HTTPException(422, "Choose a workspace ZIP.")
            return await execute(load, part.file)
