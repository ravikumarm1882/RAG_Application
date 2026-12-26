"""Authenticated document storage. Keys stay in the server environment."""
import base64
import hashlib
import io
import os
import shutil
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"\x00DocGems\x01"
MARKER = ".docgems-key"
PENDING = MARKER + ".pending"
HEADER = len(MAGIC) + 16 + 12
OVERHEAD = HEADER + 16


class DocumentKeyError(RuntimeError):
    pass


def keys(variable="DOCGEMS_DOCUMENT_KEYS"):
    value = os.getenv(variable)
    result = {}
    if value is None:
        return result
    for item in value.split(","):
        try:
            key = base64.b64decode(item.strip(), validate=True)
        except ValueError:
            key = b""
        if len(key) != 32:
            raise DocumentKeyError(f"Each key in {variable} must be 32 bytes encoded as standard Base64.")
        result[hashlib.sha256(key).digest()[:16]] = key
    return result


def seal(data, context, ring):
    key_id = next(iter(ring))
    nonce = os.urandom(12)
    header = MAGIC + key_id + nonce
    return header + AESGCM(ring[key_id]).encrypt(nonce, data, header + context)


def unlock(data, context, ring):
    if not data.startswith(MAGIC) or len(data) < OVERHEAD:
        raise DocumentKeyError("Invalid encrypted document. Check storage and migration status.")
    key = ring.get(data[len(MAGIC):HEADER-12])
    if key is None:
        raise DocumentKeyError("Required document key is unavailable.")
    try:
        return AESGCM(key).decrypt(data[HEADER-12:HEADER], data[HEADER:], data[:HEADER] + context)
    except InvalidTag:
        raise DocumentKeyError("Document authentication failed.") from None


def library_id(root, ring):
    marker = root / MARKER
    if marker.is_symlink():
        raise DocumentKeyError("Invalid document key marker.")
    return unlock(marker.read_bytes(), b"library", ring)


def prepare(root):
    ring = keys()
    if (root / PENDING).exists():
        raise DocumentKeyError("Finish document migration before uploading.")
    marker = root / MARKER
    if marker.exists() or marker.is_symlink():
        library_id(root, ring)
    elif ring:
        from .pipeline import documents
        if next(documents(root), None) or (root / ".docgems").exists():
            raise DocumentKeyError("Migrate existing documents before uploading.")
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=root, prefix=".key-", delete=False) as output:
            output.write(seal(os.urandom(32), b"library", ring))
        try:
            os.link(output.name, marker)
        except FileExistsError:
            library_id(root, ring)
        finally:
            Path(output.name).unlink(missing_ok=True)
    return ring


def name_hash(root, path):
    return hashlib.sha256(path.relative_to(root).as_posix().encode()).hexdigest()


def context(root, path, identity):
    if path.parent.parent == root / ".docgems":
        name = path.parent.name
    elif path.parent.name.startswith(".upload-") and path.parent.parent == root:
        name = path.name
    else:
        name = name_hash(root, path)
    return identity + name.encode()


def stage_file(root, target, directory, source, ring):
    staged = directory / name_hash(root, target)
    with staged.open("xb") as output:
        if ring:
            output.write(seal(source.read(), context(root, target, library_id(root, ring)), ring))
        else:
            shutil.copyfileobj(source, output, length=1024**2)
    return staged


def encrypted_root(path):
    for root in path.parents:
        marker = root / MARKER
        if marker.is_file() or marker.is_symlink():
            return root
        if (root / PENDING).exists():
            raise DocumentKeyError("Finish document migration before reading.")
    return None


def binary(path):
    path = Path(path)
    root = encrypted_root(path)
    if root is None:
        stream = path.open("rb")
        if stream.read(len(MAGIC)) == MAGIC:
            stream.close()
            raise DocumentKeyError("Encrypted document is missing its library marker.")
        stream.seek(0)
        return stream
    ring = keys()
    identity = library_id(root, ring)
    return io.BytesIO(unlock(path.read_bytes(), context(root, path, identity), ring))


def text_stream(path, **kwargs):
    return io.TextIOWrapper(binary(path), encoding="utf-8-sig", **kwargs)


def logical_size(path):
    size = path.stat().st_size
    if encrypted_root(path) is not None:
        if size < OVERHEAD:
            raise DocumentKeyError("Truncated encrypted document.")
        size -= OVERHEAD
    return size


def export_file(archive, path, name):
    with binary(path) as source:
        archive.writestr(name, source.read())
