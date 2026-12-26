"""Encrypted OCI document replicas and bounded recycle-bin retention."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import time
from uuid import uuid4

from fastapi import HTTPException

from . import document_crypto as crypto, catalog


def days(name):
    value = os.getenv("DOCGEMS_" + name + "_DAYS", "0")
    if not value.isdecimal() or int(value) > 3650:
        raise ValueError("Invalid retention days")
    return int(value)


def enabled():
    provider = os.getenv("DOCGEMS_DOCUMENT_STORE", "local")
    if provider not in ("local", "oci"):
        raise ValueError("Invalid document store")
    return provider == "oci"


def validate():
    for setting in ("TRASH", "EXPIRE", "ARCHIVE"):
        days(setting)
    if days("EXPIRE") and not days("TRASH"):
        raise ValueError("Expiration requires recycle-bin retention")
    if enabled():
        if (not crypto.keys() or not os.getenv("DOCGEMS_DOCUMENT_BUCKET") or
                not re.fullmatch("[a-z][a-z0-9_-]{2,48}", os.getenv("DOCGEMS_OBJECT_PREFIX", ""))):
            raise ValueError("Set document encryption, dedicated bucket and deployment prefix")
        if os.getenv("DOCGEMS_DOCUMENT_BUCKET") == os.getenv("DOCGEMS_BACKUP_BUCKET"):
            raise ValueError("Use a separate document bucket")


class Objects:
    def __init__(self, client=None, namespace=None):
        validate()
        if not enabled():
            raise ValueError("OCI disabled")
        if client is None:
            import oci
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            client = oci.object_storage.ObjectStorageClient(config={}, signer=signer)
        self.client = client
        self.namespace = namespace or client.get_namespace().data
        self.bucket = os.environ["DOCGEMS_DOCUMENT_BUCKET"]
        self.prefix = os.environ["DOCGEMS_OBJECT_PREFIX"] + "/documents/"

    def key(self, root, target, raw):
        scope = crypto.library_id(root, crypto.keys())
        return self.prefix + hashlib.sha256(scope).hexdigest() + "/" + hashlib.sha256(raw).hexdigest()

    def put(self, root, target, source):
        raw = source.read_bytes()
        ring = crypto.keys()
        identity = crypto.library_id(root, ring)
        crypto.unlock(raw, crypto.context(root, target, identity), ring)
        name = self.key(root, target, raw)
        args = (self.namespace, self.bucket, name)
        self.client.put_object(*args, put_object_body=raw)
        if self.get(name) != raw:
            raise RuntimeError("Object verification failed")
        return name

    def get(self, name):
        raw = self.client.get_object(self.namespace, self.bucket, name).data.content
        if hashlib.sha256(raw).hexdigest() != name.split("/")[-1]:
            raise RuntimeError("Object integrity failure")
        return raw

    def read(self, root, target):
        raw = self.get(self.key(root, target, target.read_bytes()))
        ring = crypto.keys()
        return io.BytesIO(crypto.unlock(raw, crypto.context(root, target, crypto.library_id(root, ring)), ring))

    def list(self):
        start = None
        while True:
            page = self.client.list_objects(self.namespace, self.bucket, prefix=self.prefix,
                                            fields="name,timeCreated,size,storageTier", start=start).data
            for item in page.objects:
                if re.fullmatch(re.escape(self.prefix) + r"[0-9a-f]{64}/[0-9a-f]{64}", item.name):
                    yield item
            start = page.next_start_with
            if not start:
                break


def safe_folder(root, name):
    path = root / name
    if path.is_symlink() or path.resolve() != root.resolve() / name:
        raise ValueError("Unsafe storage path")
    return path


def purge_replicas(owner):
    if not enabled() or not owner.exists():
        return
    scopes = set()
    parent = safe_folder(owner, "workspaces")
    for path in [owner, *(parent.iterdir() if parent.is_dir() else [])]:
        if path.is_symlink():
            raise ValueError("Invalid workspace")
        root = safe_folder(path, "documents")
        if (root / crypto.MARKER).is_file():
            scopes.add(hashlib.sha256(crypto.library_id(root, crypto.keys())).hexdigest())
    if scopes:
        store = Objects()
        try:
            for item in store.list():
                if item.name.split("/")[-2] in scopes:
                    store.client.delete_object(store.namespace, store.bucket, item.name)
        except Exception:
            raise RuntimeError("Cloud cleanup pending") from None


def recycle(root, target, backup):
    if not days("TRASH"):
        return
    directory = safe_folder(root, ".recycle")
    directory.mkdir(exist_ok=True)
    item = uuid4().hex
    temp = directory / ("." + item)
    temp.mkdir()
    metadata = dict(name=target.relative_to(root).as_posix(), deleted=int(time.time()))
    ring = crypto.keys()
    raw = json.dumps(metadata).encode()
    if ring:
        raw = crypto.seal(raw, crypto.library_id(root, ring) + item.encode(), ring)
    try:
        (temp / "meta").write_bytes(raw)
        shutil.copy2(backup, temp / "content")
        temp.rename(directory / item)
        return item
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def trash(root):
    folder = safe_folder(root, ".recycle")
    if not folder.is_dir():
        return
    ring = crypto.keys()
    for entry in sorted(folder.iterdir()):
        if not re.fullmatch("[0-9a-f]{32}", entry.name):
            continue
        safe_folder(folder, entry.name)
        raw = safe_folder(entry, "meta").read_bytes()
        if ring:
            raw = crypto.unlock(raw, crypto.library_id(root, ring) + entry.name.encode(), ring)
        metadata = json.loads(raw)
        path = safe_folder(entry, "content")
        yield dict(id=entry.name, name=metadata["name"], deleted=metadata["deleted"],
                   bytes=path.stat().st_size - (crypto.OVERHEAD if ring else 0))


def trash_file(root, item):
    if not re.fullmatch("[0-9a-f]{32}", item):
        raise HTTPException(404, "Item unavailable.")
    return safe_folder(safe_folder(safe_folder(root, ".recycle"), item), "content")


def undelete(root, item, directory):
    row = next((row for row in trash(root) if row["id"] == item), None)
    if not row:
        raise HTTPException(404, "Item unavailable.")
    target = root / row["name"]
    if (target.exists() or not target.resolve().is_relative_to(root.resolve()) or
            target.resolve() != root.resolve() / row["name"] or not target.parent.is_dir()):
        raise HTTPException(409, "Restore requires the original folder and an unused name.")
    raw = trash_file(root, item).read_bytes()
    ring = crypto.prepare(root)
    if ring:
        raw = crypto.unlock(raw, crypto.context(root, target, crypto.library_id(root, ring)), ring)
    return target, crypto.stage_file(root, target, directory, io.BytesIO(raw), ring)


def reclaim(root, item):
    shutil.rmtree(trash_file(root, item).parent)


def reconcile(root, store, live, migrate=False):
    from .library import sources
    size = 0
    for target in sources(root).values():
        for path in (target, *catalog.versions(root, target)):
            size += crypto.logical_size(path)
            if store:
                name = store.put(root, target, path) if migrate else store.key(root, target, path.read_bytes())
                live.add(name)
    for row in trash(root):
        size += row["bytes"]
        if store:
            path = trash_file(root, row["id"])
            target = root / row["name"]
            name = store.put(root, target, path) if migrate else store.key(root, target, path.read_bytes())
            live.add(name)
    return size
