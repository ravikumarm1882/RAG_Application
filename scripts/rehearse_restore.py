"""Run only inside the disposable lab after the account integration suite."""
import os
import base64
from io import BytesIO
from types import SimpleNamespace
from rag_training import document_crypto as crypto
from rag_training.index_worker import Workers
from rag_training.library import revision, sources
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from qdrant_client import QdrantClient

from rag_training import recovery, organizations
from rag_training.pipeline import RAGPipeline
from rag_training.vector_cloud import Config, Remote


def main():
    source = os.environ["DOCGEMS_TEST_DSN"]
    if source != "postgresql://postgres:test-only@127.0.0.1:5432/postgres":
        raise RuntimeError("Use DocGems Lab")
    suffix = uuid4().hex
    target = "docgems_restore_" + suffix
    dsn = source.rsplit("/", 1)[0] + "/" + target
    config = Config("http://127.0.0.1:6333", "lab_" + suffix, "")
    key = os.urandom(32)
    owner, outsider, org = uuid4(), uuid4(), uuid4()
    initial = Path.cwd()
    with psycopg.connect(source, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        try:
            with db.transaction():
                for uid in (owner, outsider):
                    db.execute("INSERT INTO docgems.profiles(id,email,display_name) VALUES(%s,%s,'Fixture')",
                               (uid, str(uid) + "@example.org"))
                db.execute("INSERT INTO docgems.organizations(id,name,owner_id) VALUES(%s,'Lab',%s)", (org, owner))
                db.execute("INSERT INTO docgems.organization_members(org_id,user_id,role) VALUES(%s,%s,'owner')",
                           (org, owner))
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    os.chdir(tmp)
                    with patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS=base64.b64encode(os.urandom(32)).decode()):
                        vector_drill(config, key, source, dsn, str(owner))
                finally:
                    os.chdir(initial)
            with psycopg.connect(dsn, row_factory=dict_row) as restored:
                assert not restored.execute("SELECT 1 FROM docgems.sessions").fetchone()
                restored.execute("SET LOCAL ROLE docgems_backend")
                restored.execute("SELECT set_config('docgems.account',%s,true)", (str(outsider),))
                try:
                    organizations.require(restored, outsider, org)
                except HTTPException as exc:
                    assert exc.status_code == 404
                else:
                    raise AssertionError("Outsider gained access")
                restored.execute("SELECT set_config('docgems.account',%s,true)", (str(owner),))
                assert organizations.require(restored, owner, org) == "owner"
        finally:
            db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target)))
            db.execute("DELETE FROM docgems.document_jobs WHERE owner=%s", (str(owner),))
            db.execute("DELETE FROM docgems.organizations WHERE id=%s", (org,))
            db.execute("DELETE FROM docgems.profiles WHERE id IN (%s,%s)", (owner, outsider))
            client = QdrantClient(url=config.url, check_compatibility=False)
            try:
                client.delete_collection(config.namespace + "_passages_2")
            finally:
                client.close()


def vector_drill(config, key, source, target, uid):
    port = 6333

    def connect(_):
        return QdrantClient(url=f"http://127.0.0.1:{port}", check_compatibility=False, trust_env=False)

    def pipeline(name):
        root = Path(".rag/accounts") / name
        rag = RAGPipeline(root, embedder=lambda text: [1., 0.], embedding_model="test")
        rag.store.cloud = Remote(config, root)
        return rag

    with patch.object(Config, "connect", connect):
        for name in ("first", "second"):
            docs = Path(".rag/accounts") / name / "documents"
            docs.mkdir(parents=True)
            path = docs / "policy.txt"
            crypto.stage_file(docs, path, docs, BytesIO((name+" policy").encode()), crypto.prepare(docs)).replace(path)
            pipeline(name).index(docs)
        base = Path(".rag/accounts")
        root = base / uid / "documents"
        root.mkdir(parents=True)
        pending = root / "pending.txt"
        staged = crypto.stage_file(root, pending, Path("."), BytesIO(b"pending document"), crypto.prepare(root))
        def workers(dsn):
            accounts = SimpleNamespace(connection=lambda: psycopg.connect(dsn, row_factory=dict_row))
            return Workers(accounts, base)
        job = workers(source).submit(root, SimpleNamespace(owner=base/uid, workspace="default"),
                                     uid, revision(sources(root)), {pending: staged})
        archive = recovery.backup(Path(".rag"), Path("out"), source, key, config)
        port = 6335
        summary = recovery.restore(archive, key, Path("restored"), target, port)
        assert summary["snapshots"] == 1
        os.chdir("restored")
        restored = workers(target)
        assert restored.queue.history(uid, "default", job["id"])[0]["state"] == "queued"
        folder = root / (".upload-job-"+job["id"])
        assert (folder / "job").is_file()
        raw = (folder / crypto.name_hash(root, pending)).read_bytes()
        ring = crypto.keys()
        assert crypto.unlock(raw, crypto.context(root, pending, crypto.library_id(root, ring)), ring) == b"pending document"
        for name in ("first", "second"):
            rag = pipeline(name)
            assert rag.store.ready()
            hits = rag.store.search(lambda: [1., 0.], 4, mode="hybrid", question="policy",
                                    files=["policy.txt"], include_vectors=True)
            assert len(hits) == 1 and hits[0]["text"] == name + " policy"
            path = Path(".rag/accounts") / name / "documents/policy.txt"
            with crypto.text_stream(path) as stream:
                assert stream.read() == hits[0]["text"]


if __name__ == "__main__":
    main()
