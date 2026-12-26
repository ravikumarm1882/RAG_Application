"""Bounded, resumable single-file uploads. Re-selecting the file resumes the same digest."""
import hashlib
import io
import re
import shutil

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from . import document_crypto as crypto
from .document_storage import safe_folder
from .index_worker import Writer

BLOCK = 4 * 1024 * 1024


def receive(root, actor, parts, limits, checksum, offset, length):
    from .library import upload_target
    if (len(parts) != 1 or parts[0][0] != "files" or not isinstance(parts[0][1], UploadFile)
            or not re.fullmatch("[0-9a-f]{64}", checksum)
            or not 0 <= offset < length <= min(limits["file"], limits["batch"]) or offset % BLOCK):
        raise HTTPException(422, "Invalid upload range.")
    part = parts[0][1]
    target = upload_target(root, part.filename)
    if part.size != min(BLOCK, length-offset):
        raise HTTPException(422, "Invalid part size.")
    scope = hashlib.sha256(str(actor).encode()).hexdigest()
    folder = safe_folder(root, ".upload-parts-" + scope)
    lock = Writer(folder)
    if not lock.acquire():
        raise HTTPException(409, "Another transfer is active.")
    try:
        ring = crypto.prepare(root)
        identity = crypto.library_id(root, ring) if ring else b""
        tag = hashlib.sha256(f"{scope}:{checksum}:{length}:{target.name}".encode()).hexdigest()
        marker = safe_folder(folder, "tag")
        if not marker.exists() or marker.read_text() != tag:
            if offset:
                raise HTTPException(409, "Select the original file to resume.")
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir(mode=0o700)
            marker.write_text(tag)

        def context(i):
            return identity + b"/transfer/" + tag.encode() + str(i).encode()

        raw = part.file.read()
        tmp = safe_folder(folder, "tmp")
        tmp.write_bytes(crypto.seal(raw, context(offset), ring) if ring else raw)
        tmp.replace(safe_folder(folder, str(offset)))
        for i in range(0, length, BLOCK):
            if not safe_folder(folder, str(i)).exists():
                return {"offset": i}
        data = io.BytesIO()
        for i in range(0, length, BLOCK):
            block = safe_folder(folder, str(i)).read_bytes()
            data.write(crypto.unlock(block, context(i), ring) if ring else block)
        if data.tell() != length or hashlib.sha256(data.getbuffer()).hexdigest() != checksum:
            shutil.rmtree(folder)
            raise HTTPException(422, "Transfer verification failed. Start again.")
        shutil.rmtree(folder)
        data.seek(0)
        return [("files", UploadFile(data, size=length, filename=part.filename))]
    finally:
        lock.release()
