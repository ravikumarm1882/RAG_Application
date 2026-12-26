"""Offline, coordinated DocGems backups. Never load desktop .env or expose keys via argv."""
import argparse
import base64
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import httpx
import portalocker
import psycopg

from . import vector_cloud
from .operations import read, save

MAGIC = b"DGB1"
BLOCK = 1024 * 1024
ARCHIVE = re.compile(r"docgems-[0-9]{10}-[a-f0-9]{32}\.dgb")
SNAPSHOT = re.compile(r"[a-z][a-z0-9_]{2,39}_passages_[0-9]+\.snapshot")


def seal(source, target, key):
    cipher = AESGCM(key)
    identity = os.urandom(16)
    target.write(MAGIC + identity)
    index = 0
    while True:
        chunk = source.read(BLOCK)
        nonce = os.urandom(12)
        data = cipher.encrypt(nonce, chunk, MAGIC + identity + index.to_bytes(8, "big"))
        target.write(len(data).to_bytes(4, "big") + nonce + data)
        if not chunk:
            return
        index += 1


def unseal(source, target, key):
    cipher = AESGCM(key)
    header = source.read(20)
    if len(header) != 20 or not header.startswith(MAGIC):
        raise ValueError("Invalid backup")
    index = 0
    while True:
        size = int.from_bytes(source.read(4), "big")
        if not 16 <= size <= BLOCK + 16:
            raise ValueError("Backup truncated")
        nonce = source.read(12)
        data = source.read(size)
        if len(data) != size:
            raise ValueError("Incomplete backup")
        chunk = cipher.decrypt(nonce, data, header + index.to_bytes(8, "big"))
        if not chunk:
            if source.read(1):
                raise ValueError("Trailing data")
            return
        if target is not None:
            target.write(chunk)
        index += 1


def postgres(tool, dsn, *args):
    params = psycopg.conninfo.conninfo_to_dict(dsn)
    allowed = ("host", "port", "dbname", "user", "password", "sslmode", "sslrootcert",
               "sslcert", "sslkey", "connect_timeout", "channel_binding", "application_name")
    if not params.get("dbname") or set(params) - set(allowed):
        raise ValueError("Use a dedicated database connection")
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LD_LIBRARY_PATH", "SystemRoot", "LANG")}
    env.update({"PG" + k.upper(): v for k, v in params.items()})
    env["PGDATABASE"] = env.pop("PGDBNAME")
    subprocess.run([tool, "--no-password", *args], check=True, env=env, timeout=3600,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def snapshots(folder, config):
    count = 0
    with vector_cloud.connection(config) as client:
        for collection in client.get_collections().collections:
            name = collection.name
            if not re.fullmatch(re.escape(config.namespace) + r"_passages_[0-9]+", name):
                continue
            snap = client.create_snapshot(collection_name=name, wait=True)
            if not re.fullmatch(r"[\w.-]+\.snapshot", snap.name):
                raise ValueError("Invalid snapshot name")
            url = f"{config.url}/collections/{name}/snapshots/{snap.name}"
            try:
                with httpx.stream("GET", url, headers={"api-key": config.key}, trust_env=False, timeout=300) as response:
                    response.raise_for_status()
                    with (folder / (name + ".snapshot")).open("xb") as stream:
                        for chunk in response.iter_bytes():
                            stream.write(chunk)
                if not (folder / (name + ".snapshot")).stat().st_size:
                    raise ValueError("Empty snapshot")
                count += 1
            finally:
                client.delete_snapshot(collection_name=name, snapshot_name=snap.name, wait=True)
    return count


def pack(root, temp, dsn, config):
    dump = temp / "database.dump"
    postgres("pg_dump", dsn, "--format=custom", "--schema=docgems", "--exclude-table-data=docgems.sessions",
             "--file", str(dump))
    postgres("pg_restore", dsn, "--list", str(dump))
    count = snapshots(temp, config) if config else 0
    files = 0
    with tarfile.open(temp / "bundle.tar", "w") as archive:
        for path in root.rglob("*"):
            relative = path.relative_to(root)
            if relative.parts[0] in ("operations", "models"):
                continue
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError("Unsafe backup entry")
            if path.is_file():
                if path.name == "remote.json":
                    remote = read(path, {})
                    if not config or not (temp / f"{config.namespace}_passages_{remote['dimensions']}.snapshot").is_file():
                        raise ValueError("Missing cloud collection")
                files += 1
                archive.add(path, arcname=".rag/" + relative.as_posix(), recursive=False)
        summary = dict(files=files, snapshots=count, at=int(time.time()), format=1)
        save(temp / "manifest.json", summary)
        for path in [dump, temp / "manifest.json", *temp.glob("*.snapshot")]:
            archive.add(path, arcname=path.name, recursive=False)
    return summary


def upload(path, bucket):
    import oci
    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    client = oci.object_storage.ObjectStorageClient(config={}, signer=signer)
    namespace = client.get_namespace().data
    oci.object_storage.UploadManager(client).upload_file(namespace, bucket, path.name, str(path))
    head = client.head_object(namespace, bucket, path.name)
    if int(head.headers["content-length"]) != path.stat().st_size:
        raise ValueError("Incomplete upload")


def record_status(status, entry):
    history = read(status, {}).get("history", [])
    save(status, dict(entry, history=[entry, *history[:29]]))


def backup(root, destination, dsn, key, config=None, keep=7, bucket=None):
    root, destination = root.resolve(), destination.resolve()
    if not root.is_dir() or destination.is_relative_to(root) or not 1 <= keep <= 365:
        raise ValueError("Invalid source, backup folder or retention")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    status = root / "operations/backup.json"
    with portalocker.Lock(str(destination / "worker.lock"), timeout=0):
        try:
            with tempfile.TemporaryDirectory(dir=destination) as tmp:
                temp = Path(tmp)
                summary = pack(root, temp, dsn, config)
                path = destination / f"docgems-{summary['at']}-{uuid4().hex}.dgb"
                encrypted = temp / "sealed"
                with (temp / "bundle.tar").open("rb") as source, encrypted.open("xb") as target:
                    seal(source, target, key)
                    target.flush()
                    os.fsync(target.fileno())
                with encrypted.open("rb") as stream:
                    unseal(stream, None, key)
                encrypted.replace(path)
            if bucket:
                upload(path, bucket)
            previous = sorted((p for p in destination.iterdir() if ARCHIVE.fullmatch(p.name)
                               and p != path and p.is_file() and not p.is_symlink()), reverse=True)
            for old in previous[keep-1:]:
                old.unlink()
            record_status(status, dict(summary, ok=True, offsite=bool(bucket), archive=path.name, bytes=path.stat().st_size))
            return path
        except Exception:
            record_status(status, dict(ok=False, at=int(time.time())))
            raise


def unpack(archive, key, folder):
    with archive.open("rb") as source, tempfile.TemporaryFile(dir=folder) as temp:
        unseal(source, temp, key)
        temp.seek(0)
        with tarfile.open(fileobj=temp, mode="r:") as bundle:
            for item in bundle:
                path = PurePosixPath(item.name)
                if (not item.isfile() or path.is_absolute() or ".." in path.parts or
                        "\\" in item.name or ":" in item.name or
                        not (item.name in ("manifest.json", "database.dump") or
                             SNAPSHOT.fullmatch(item.name) or item.name.startswith(".rag/"))):
                    raise ValueError("Unexpected archive entry")
                target = folder / path
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open("xb") as output:
                    shutil.copyfileobj(bundle.extractfile(item), output)
    summary = read(folder / "manifest.json", {})
    if (summary.get("format") != 1 or not (folder / "database.dump").is_file() or
            len(list(folder.glob("*.snapshot"))) != summary["snapshots"] or
            sum(p.is_file() for p in (folder / ".rag").rglob("*")) != summary["files"]):
        raise ValueError("Manifest mismatch")
    return summary


def restore(archive, key, folder, dsn, port=6333):
    """Only a pre-created, empty local rehearsal database and empty local vector server."""
    params = psycopg.conninfo.conninfo_to_dict(dsn)
    if (os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE") or params.get("host") != "127.0.0.1" or
            not re.fullmatch(r"docgems_restore_[a-z0-9_]+", params.get("dbname", "")) or
            set(params) - {"host", "port", "dbname", "user", "password", "sslmode"}):
        raise ValueError("Isolated restore database required")
    folder.mkdir(mode=0o700, exist_ok=False)
    summary = unpack(archive, key, folder)
    with psycopg.connect(dsn) as db:
        if db.execute("SELECT to_regnamespace('docgems')").fetchone()[0] is not None:
            raise ValueError("Restore requires an empty target")
    if summary["snapshots"]:
        with httpx.Client(base_url=f"http://127.0.0.1:{int(port)}", trust_env=False, timeout=600) as client:
            if client.get("/collections").raise_for_status().json()["result"]["collections"]:
                raise ValueError("Restore requires an empty vector server")
            for path in folder.glob("*.snapshot"):
                with path.open("rb") as stream:
                    response = client.post(f"/collections/{path.stem}/snapshots/upload?priority=snapshot&wait=true",
                                           files={"snapshot": (path.name, stream)})
                    response.raise_for_status()
    postgres("pg_restore", dsn, "--single-transaction", "--exit-on-error", "--no-owner",
             "--dbname", params["dbname"], str(folder / "database.dump"))
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["create", "preview", "restore"])
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    env = os.environ
    key = base64.b64decode(Path(env["DOCGEMS_BACKUP_KEY_FILE"]).read_bytes().strip(), validate=True)
    if len(key) != 32:
        raise ValueError("A separate 32 byte key is required")
    if args.action == "preview":
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(unpack(args.archive, key, Path(tmp))))
    elif args.action == "restore":
        print(json.dumps(restore(args.archive, key, args.target, env["DOCGEMS_RESTORE_DSN"],
                                 int(env.get("DOCGEMS_RESTORE_PORT", "6333")))))
    elif args.offline:
        from .server import configure
        configure()
        for setting in ("DOCGEMS_DATABASE_KEYS", "DOCGEMS_DOCUMENT_KEYS"):
            if base64.b64encode(key).decode() in env.get(setting, ""):
                raise ValueError("Use an independent backup key")
        if env.get("DOCGEMS_BACKUPS") != "true":
            raise ValueError("Enable backups first")
        config = vector_cloud.Config.read() if vector_cloud.backend() == vector_cloud.CLOUD else None
        dsn = Path(env["DOCGEMS_BACKUP_DSN_FILE"]).read_text().strip()
        if psycopg.conninfo.conninfo_to_dict(dsn).get("sslmode") not in ("require", "verify-ca", "verify-full"):
            raise ValueError("Backup database connection requires TLS")
        path = backup(Path(".rag"), Path(env["DOCGEMS_BACKUP_DIR"]), dsn, key, config,
                      int(env.get("DOCGEMS_BACKUP_KEEP", "7")), env.get("DOCGEMS_BACKUP_BUCKET"))
        print("Verified", path.name)
    else:
        parser.error("Stop all writers before passing --offline")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Maintenance failed ({type(exc).__name__}). Check the runbook and isolated targets.")
