"""Private, per-library metadata. Virtual folders never become filesystem paths."""
import json
import shutil
from time import time_ns
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .document_crypto import logical_size, name_hash
from .media import fingerprint

KEEP = 5


class Labels(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str
    folder: str = Field(default="", max_length=120)
    category: str = Field(default="", max_length=80)
    tags: str = Field(default="", max_length=300)


def directory(root, path):
    parent = root / ".docgems"
    key = name_hash(root, path)
    folder = parent / key
    if parent.resolve() != root.resolve() / ".docgems" or folder.resolve() != root.resolve() / ".docgems" / key:
        raise HTTPException(409, "Invalid history directory.")
    return folder


def versions(root, path):
    folder = directory(root, path)
    return sorted((v for v in folder.glob("*.version") if v.is_file() and not v.is_symlink()),
                  reverse=True)


def labels(root, path):
    file = directory(root, path) / "labels.json"
    if file.is_file() and not file.is_symlink():
        return json.loads(file.read_text(encoding="utf-8"))
    return {}


def organize(root, path, change):
    folder = directory(root, path)
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / uuid4().hex
    temporary.write_text(change.model_dump_json(exclude={"name"}), encoding="utf-8")
    temporary.replace(folder / "labels.json")
    return {"updated": True}


def describe(root, path):
    history = [{"id": v.name, "date": int(v.name.split("-")[0]) // 1000000,
                "size": logical_size(v)} for v in versions(root, path)]
    return dict(labels=labels(root, path), versions=history, size=logical_size(path))


def storage_totals(root, files):
    files = list(files)
    from .document_storage import trash
    archived = sum(row["bytes"] for row in trash(root))
    archived += sum(logical_size(v) for p in files for v in versions(root, p))
    return dict(storage=sum(logical_size(p) for p in files) + archived,
                archived=archived, documents=len(files))


def check_batch(root, current, updates, usage, restoring=None, *, other=None):
    seen = {}
    for path in current:
        if path not in updates:
            seen[fingerprint(path)] = path.name
    for target, source in updates.items():
        digest = fingerprint(source)
        if digest in seen or (target.exists() and fingerprint(target) == digest):
            raise HTTPException(409, "Duplicate content already present in " + seen.get(digest, target.name))
        seen[digest] = target.name
    if usage:
        before = storage_totals(root, current)
        total = before["storage"]
        for path, source in updates.items():
            if restoring is None:
                total += logical_size(source)
                old = versions(root, path)
                if len(old) >= KEEP:
                    total -= logical_size(old[-1])
        other = other or {"storage": 0, "documents": 0}
        if total > max(before["storage"], usage.limits["storage"] - other["storage"]):
            raise HTTPException(413, "Storage limit exceeded including saved versions.")
        if len(set(current) | set(updates)) > max(len(current), usage.limits["documents"] - other["documents"]):
            raise HTTPException(413, "Document count limit exceeded.")


def backup_path(root, target):
    folder = directory(root, target)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{time_ns()}-{uuid4().hex}.version"


def finalize(root, target, deleted, restored):
    if deleted:
        folder = directory(root, target)
        if folder.exists():
            shutil.rmtree(folder)
    else:
        if restored:
            restored.unlink()
        for old in versions(root, target)[KEEP:]:
            old.unlink()
