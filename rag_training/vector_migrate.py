"""Offline, resumable migration between embedded Qdrant and Qdrant Cloud."""
import argparse
import json
from pathlib import Path
from shutil import rmtree
from uuid import UUID

from .store import COLLECTION, QdrantStore
from .vector_cloud import CLOUD, Config, Remote, connection


def checked(path):
    if path.resolve() != path.absolute():
        raise RuntimeError("Linked vector storage is unsupported.")
    return path


def libraries(owner):
    yield checked(owner)
    for child in checked(owner / "workspaces").glob("*"):
        if child.is_dir():
            try:
                if str(UUID(child.name)) == child.name:
                    yield checked(child)
            except ValueError:
                continue


def managed():
    root = checked(Path(".rag"))
    for owner in checked(root / "accounts").glob("*"):
        if owner.is_dir():
            try:
                name = owner.name.removeprefix("org-")
                if str(UUID(name)) == name:
                    yield from libraries(owner)
            except ValueError:
                continue
    for parent, pattern in ((root / "tenants", "*"), (root, "qdrant"), (root, "qdrant-*")):
        for path in checked(parent).glob(pattern):
            if path.is_dir():
                yield checked(path)


def markers(path):
    for marker in path.glob("*/remote.json"):
        try:
            gen = marker.parent.name
            if UUID(gen).hex != gen:
                continue
        except ValueError:
            continue
        active = json.loads(checked(marker).read_text(encoding="utf8"))
        if active["generation"] != gen or not active.get("cloud"):
            raise RuntimeError("Invalid cleanup record.")
        yield active


def cleanup(path, *, include_active=False, apply=False):
    manifest = checked(path / "active.json")
    active = json.loads(manifest.read_text(encoding="utf8")) if manifest.is_file() else {}
    retired = {item["generation"]:item for item in markers(path)}
    if include_active and active.get("cloud"):
        retired[active["generation"]] = active
    else:
        retired.pop(active.get("generation"), None)
    if apply and retired:
        remote = Remote(Config.read(), path)
        for item in retired.values():
            if UUID(item["generation"]).hex != item["generation"]:
                raise RuntimeError("Invalid cloud generation.")
            remote.remove(item)
            if item["generation"] != active.get("generation"):
                rmtree(checked(path / item["generation"]))
    return len(retired)


def retain_import(target, active):
    # The failed import directory will be removed by TemporaryDirectory.
    # Retain only the opaque cleanup descriptor outside the user's visible workspaces.
    pending = checked(target.parent.parent / ".vector-pending" / target.name / active["generation"])
    pending.mkdir(parents=True,exist_ok=True)
    (pending / "remote.json").write_text(json.dumps(active),encoding="utf8")


def pending_imports(owner, apply):
    count = 0
    for path in checked(owner / ".vector-pending").glob("*"):
        if str(UUID(path.name)) != path.name:
            raise ValueError("Invalid import record.")
        target = checked(owner / "workspaces" / path.name)
        for item in markers(checked(path)):
            if apply:
                Remote(Config.read(),target).remove(item)
                rmtree(checked(path / item["generation"]))
            count += 1
    return count


def purge_owner(owner):
    pending_imports(owner, True)
    for path in libraries(owner):
        cleanup(path, include_active=True, apply=True)


def transfer(path, target, *, apply=False):
    if target not in ("embedded", CLOUD):
        raise ValueError("Unknown target.")
    path = checked(Path(path))
    raw = json.loads(checked(path / "active.json").read_text(encoding="utf8"))
    previous = CLOUD if raw.get("cloud") else "embedded"
    source = QdrantStore(path, raw["model"])
    dest = QdrantStore(path, raw["model"])
    if CLOUD in (previous,target):
        remote = Remote(Config.read(), path)
        if previous == CLOUD:
            source.cloud = remote
        if target == CLOUD:
            dest.cloud = remote
    with source._lock():
        current = source._search_index()
        if previous == target:
            return 0
        # Older embedded manifests predate the count field. Read the actual
        # collection under lock without rewriting the user's active manifest.
        if previous == "embedded" and "count" not in current:
            client = source._reader(current)
            try:
                count = client.count(collection_name=COLLECTION, exact=True).count
            finally:
                client.close()
        else:
            count = current.get("count")
        if type(count) is not int or count <= 0:
            raise RuntimeError("Missing or invalid passage count.")
    if apply:
        generation, points = source.snapshot()
        if generation != current["generation"] or not points or len(points) != count:
            raise RuntimeError("Source index changed or is incomplete.")
        ordered = sorted(points, key=lambda point:point.id)
        chunks = [dict(point.payload,vector=point.vector) for point in ordered]
        dest.replace(chunks, expected_generation=generation, source=source)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["probe","cleanup","embedded",CLOUD])
    paths = parser.add_mutually_exclusive_group()
    paths.add_argument("--path",type=Path)
    paths.add_argument("--all",action="store_true")
    parser.add_argument("--apply",action="store_true",help="Write changes with all workers stopped")
    args = parser.parse_args()
    if args.action!="probe" and not (args.path or args.all):
        parser.error("Choose --path INDEX_DIRECTORY or --all")
    from .server import configure
    try:
        configure()
        if args.action=="probe":
            with connection(Config.read()) as client:
                client.get_collections()
            print("Qdrant Cloud connected. Collection listing succeeded.")
            return 0
        paths = [args.path] if args.path else managed()
        total = visited = pending = 0
        for path in paths:
            checked(path).resolve().relative_to(Path(".rag").resolve())
            if args.action=="cleanup":
                total += cleanup(path, apply=args.apply) + pending_imports(path,args.apply)
            elif (path / "active.json").is_file():
                total += transfer(path,args.action,apply=args.apply)
                pending += cleanup(path) + pending_imports(path,False)
            elif args.path:
                raise ValueError("No active index.")
            else:
                pending += cleanup(path) + pending_imports(path,False)
                continue
            visited += 1
        print(json.dumps(dict(applied=args.apply, directories=visited,
                              **({"retired_generations":total} if args.action=="cleanup" else
                                 {"passages":total,"cleanup_pending":pending}))))
        return int(bool(pending and args.apply))
    except Exception:
        print("Vector maintenance stopped. Check settings, index integrity, permissions and connectivity. "
              "Keep the service stopped until migration or rollback and cleanup succeed.")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
