"""Offline hosted storage inventory and policy enforcement. Preview by default."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import time

from . import document_storage as storage
from .library import sources, revision, apply_change
from .operations import read, save

DAY = 86400


def libraries(base):
    if not base.is_dir() or base.is_symlink():
        raise ValueError("Hosted account volume missing")
    for owner in base.iterdir():
        if owner.name.startswith("."):
            continue
        if owner.is_symlink():
            raise ValueError("Unsafe owner")
        if not owner.is_dir():
            continue
        parent = storage.safe_folder(owner, "workspaces")
        for directory in [owner, *(parent.iterdir() if parent.is_dir() else [])]:
            if directory.is_symlink():
                raise ValueError("Unsafe workspace")
            root = storage.safe_folder(directory, "documents")
            if root.is_dir() or (directory / "active.json").exists():
                yield owner, root


def inspect_library(owner, root, store, live, counts, now, apply, migrate, queue):
    from .api import configured_pipeline
    from . import workspaces
    files = sources(root)
    retention, expiry = storage.days("TRASH"), storage.days("EXPIRE")
    for row in storage.trash(root):
        if retention and now-row["deleted"] >= retention*DAY:
            counts["reclaimable"] += 1
            if apply:
                storage.reclaim(root, row["id"])
    expired = {p: None for p in files.values() if expiry and now-p.stat().st_mtime >= expiry*DAY}
    counts["expired"] += len(expired)
    pipeline = None
    if expired or (root.parent / "active.json").exists():
        pipeline = configured_pipeline(root.parent, strategy="auto")
    if apply and expired:
        key = "default" if root.parent == owner else root.parent.name
        workspaces.configure(pipeline, workspaces.settings(owner, key))
        apply_change(root, pipeline, revision(files), expired, lambda *_: None, personal=True)
        files = sources(root)
    indexed = set()
    if pipeline and pipeline.store.manifest.exists():
        _, points = pipeline.store.snapshot(with_vectors=False)
        indexed = {point.payload["file"] for point in points}
    counts["unindexed_files"] += len(set(files)-indexed)
    counts["orphan_index_sources"] += len(indexed-set(files))
    counts["bytes"] += storage.reconcile(root, store, live, migrate)
    counts["libraries"] += 1
    for folder in root.glob(".upload-*"):
        if folder.is_symlink() or not folder.is_dir() or now-folder.stat().st_mtime < DAY:
            continue
        match = re.fullmatch(r"\.upload-job-([a-f0-9]{32})", folder.name)
        if match:
            if queue is None:
                continue
            rows = queue.history(job=match[1])
            if rows and rows[0]["state"] not in ("cancelled", "complete"):
                continue
        elif not re.fullmatch(r"\.upload-parts-[a-f0-9]{64}", folder.name):
            continue
        counts["abandoned_transfers"] += 1
        if apply:
            shutil.rmtree(folder)


def cloud_policy(store, live, counts, now, apply=False, prune=False, known=()):
    missing = set(live)
    candidates = []
    archive = storage.days("ARCHIVE")
    scopes = {name.rsplit("/", 1)[0] for name in live} | set(known)
    for item in store.list():
        age = now - item.time_created.timestamp()
        if item.name in live:
            missing.discard(item.name)
            if archive and age >= archive*DAY and item.storage_tier == "Standard":
                counts["cold_candidates"] += 1
                if apply:
                    from oci.object_storage.models import UpdateObjectStorageTierDetails
                    store.client.update_object_storage_tier(store.namespace, store.bucket,
                        UpdateObjectStorageTierDetails(object_name=item.name, storage_tier="InfrequentAccess"))
        else:
            counts["unreferenced"] += 1
            if age >= DAY and item.name.rsplit("/", 1)[0] in scopes:
                candidates.append(item.name)
    counts["missing_objects"] = len(missing)
    counts["eligible_for_prune"] = len(candidates)
    if apply and prune:
        if missing or not scopes:
            raise ValueError("Cannot prune without a complete verified inventory")
        for name in live:
            store.get(name)
        for name in candidates:
            store.client.delete_object(store.namespace, store.bucket, name)
            counts["pruned"] += 1


def inspect_vectors(base, counts):
    from . import vector_cloud as cloud
    if cloud.backend() != cloud.CLOUD:
        return
    config = cloud.Config.read()
    active = set()
    for _, root in libraries(base):
        manifest = root.parent / "active.json"
        if manifest.exists():
            entry = read(manifest, {})
            remote = cloud.Remote(config, root.parent)
            active.add((remote.collection(entry["dimensions"]), remote.token(entry["generation"])))
    with cloud.connection(config) as client:
        for collection in client.get_collections().collections:
            if not re.fullmatch(re.escape(config.namespace) + r"_passages_[0-9]+", collection.name):
                continue
            offset = None
            while True:
                points, offset = client.scroll(collection_name=collection.name, offset=offset, limit=256,
                                               with_payload=["scope"], with_vectors=False)
                counts["unmatched_cloud_points"] += sum(
                    (collection.name, (point.payload or {}).get("scope")) not in active for point in points)
                if offset is None:
                    break


def run(base, store=None, queue=None, *, apply=False, migrate=False, prune=False):
    storage.validate()
    if (migrate or prune) and (not apply or not store):
        raise ValueError("Migration and pruning require OCI and --apply")
    now = time.time()
    counts = Counter(bytes=0, libraries=0)
    live, known = set(), set()
    for owner, root in libraries(base):
        if store and (root / ".docgems-key").is_file():
            known.add(store.key(root, None, b"").rsplit("/", 1)[0])
        inspect_library(owner, root, store, live, counts, now, apply, migrate, queue)
    inspect_vectors(base, counts)
    if store:
        cloud_policy(store, live, counts, now, apply, prune, known)
    report = base.parent / "operations/storage.json"
    previous = read(report, {})
    if previous and now-previous["at"] >= 3600:
        growth = round((counts["bytes"]-previous["bytes"])*DAY/(now-previous["at"]))
        counts.update(bytes_per_day=growth, forecast_30d=max(0, counts["bytes"]+30*growth))
    result = dict(counts, at=int(now), applied=apply)
    if apply and (not previous or now-previous["at"] >= 3600):
        save(report, result)
    return result


def main():
    from .server import configure
    from .api import ACCOUNT_ROOT, access_mode
    from .google_login import GoogleLogin
    from .index_worker import enabled, Queue
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("apply", "migrate", "prune", "offline"):
        parser.add_argument("--"+flag, action="store_true")
    opts = parser.parse_args()
    configure()
    if access_mode() != "supabase" or not opts.offline:
        parser.error("Stop API and workers and specify --offline for hosted maintenance.")
    queue = Queue(GoogleLogin().accounts) if enabled() else None
    print(json.dumps(run(ACCOUNT_ROOT, storage.Objects() if storage.enabled() else None, queue,
                         apply=opts.apply, migrate=opts.migrate, prune=opts.prune)))


if __name__ == "__main__":
    main()
