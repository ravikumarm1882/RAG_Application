"""Offline, resumable conversion and rotation of DocGems document libraries."""
import argparse
import base64
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from dotenv import load_dotenv

from .document_crypto import (MAGIC, MARKER, PENDING, DocumentKeyError, context,
                              keys, seal, unlock)
from .pipeline import documents


def replace(path, payload):
    stream = NamedTemporaryFile(dir=path.parent, prefix=".encrypt-", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def checked(path):
    if path.is_symlink() or path.resolve() != path.absolute():
        raise DocumentKeyError("Linked paths cannot be migrated.")
    return path


def libraries(accounts):
    def uuid_dirs(parent, *, organizations=False):
        for child in sorted(checked(parent).glob("*")):
            try:
                name = child.name.removeprefix("org-") if organizations else child.name
                if str(UUID(name)) == name and child.is_dir():
                    yield checked(child)
            except ValueError:
                continue

    for owner in uuid_dirs(accounts, organizations=True):
        for workspace in [owner, *uuid_dirs(owner / "workspaces")]:
            root = workspace / "documents"
            if root.is_dir():
                yield checked(root)


def files(root):
    yield from documents(root)
    history = checked(root / ".docgems")
    for path in sorted(history.glob("*/*.version")):
        yield checked(path)


def convert(root, ring, apply):
    marker = checked(root / MARKER)
    pending = checked(root / PENDING)
    if marker.exists() and pending.exists():
        raise DocumentKeyError("Conflicting migration markers.")
    active = MAGIC + next(iter(ring))
    record = marker if marker.exists() else pending
    saved = record.read_bytes() if record.exists() else None
    identity = unlock(saved, b"library", ring) if saved is not None else os.urandom(32)
    if apply and saved is None:
        replace(pending, seal(identity, b"library", ring))
    changed = count = 0
    for path in files(root):
        count += 1
        data = path.read_bytes()
        aad = context(root, path, identity)
        if marker.exists() or data.startswith(MAGIC):
            data_plain = unlock(data, aad, ring)
            if data.startswith(active):
                continue
        else:
            data_plain = data
        changed += 1
        if apply:
            replace(path, seal(data_plain, aad, ring))
    if apply:
        if pending.exists():
            pending.replace(marker)
        if saved is not None and not saved.startswith(active):
            replace(marker, seal(identity, b"library", ring))
    return count, changed


def migrate(roots, *, apply=False):
    ring = keys()
    if not ring:
        raise DocumentKeyError("Set DOCGEMS_DOCUMENT_KEYS before migration.")
    roots = list(roots)
    if not roots:
        raise DocumentKeyError("No document libraries found.")
    total = changes = 0
    for root in roots:
        if not checked(root).is_dir():
            raise DocumentKeyError("Document library does not exist.")
        if root.resolve() == Path.cwd() or (root / ".git").exists() or root.resolve().parent == root.resolve():
            raise DocumentKeyError("Select a dedicated document directory, not a project or drive root.")
        if any((parent / MARKER).exists() or (parent / PENDING).exists() for parent in root.absolute().parents):
            raise DocumentKeyError("Select the original document library root.")
        count, changed = convert(root, ring, False)
        total += count
        changes += changed
    if apply:
        for root in roots:
            convert(root, ring, True)
    return total, changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    targets = parser.add_mutually_exclusive_group(required=True)
    targets.add_argument("--accounts", type=Path, help="Account storage root, normally .rag/accounts")
    targets.add_argument("--library", type=Path, help="One document directory")
    targets.add_argument("--generate-key", action="store_true", help="Print a new secret to a private terminal")
    parser.add_argument("--apply", action="store_true", help="Rewrite files after preflight. Stop the API first.")
    args = parser.parse_args()
    if args.generate_key:
        print(base64.b64encode(os.urandom(32)).decode())
        return
    load_dotenv(Path(".env"))
    try:
        roots = libraries(args.accounts) if args.accounts else [args.library]
        total, changes = migrate(roots, apply=args.apply)
    except (DocumentKeyError, OSError) as exc:
        parser.error(str(exc))
    print(f"Checked {total} files. {changes} {'rewritten' if args.apply else 'would be rewritten (dry run)'}.")


if __name__ == "__main__":
    main()
