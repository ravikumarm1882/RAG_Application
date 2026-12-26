import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from rag_training import document_crypto as crypto, document_storage as storage, lifecycle
from rag_training.index_worker import Workers
from rag_training.job_queue import Queue
from rag_training.library import revision, sources
from rag_training.transfers import receive, BLOCK


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        env = patch.dict(os.environ, dict(
            DOCGEMS_DOCUMENT_KEYS=base64.b64encode(os.urandom(32)).decode(),
            DOCGEMS_TRASH_DAYS="1"), clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.base = Path(".rag/accounts")
        self.root = self.base / "test" / "documents"
        self.root.mkdir(parents=True)
        self.target = self.root / "sample.txt"
        self.ring = crypto.prepare(self.root)

    def test_background_api_and_expiry(self):
        from fastapi.testclient import TestClient
        from rag_training.api import create_app
        from rag_training.pipeline import RAGPipeline
        os.environ.update(DOCGEMS_JOB_QUEUE="true", RAG_DOCS_DIR=str(self.root), DOCGEMS_INDEX_WORKERS="1")
        pipeline = RAGPipeline(self.root.parent, embedder=lambda _: [1., 0.], embedding_model="fixture")
        with patch("rag_training.api.load_dotenv"), patch("rag_training.api.configured_pipeline", return_value=pipeline):
            app = create_app()
            with TestClient(app, client=("127.0.0.1", 5555), base_url="http://localhost") as client:
                url = "/v1/documents"
                rev = client.get(url).json()["revision"]
                response = client.post(url+"/upload?revision="+rev, files={"files": ("sample.txt", b"sample")},
                                       headers={"origin": "http://localhost", "X-Document-Upload": "1"})
                self.assertEqual(response.status_code, 202, response.text)
                for _ in range(100):
                    job = client.get(url+"/job?id="+response.json()["id"]).json()
                    if job["state"] in ("complete", "dead", "retry"):
                        break
                    time.sleep(.05)
                self.assertEqual(job["state"], "complete", job)
                self.assertEqual(app.state.workers.online(), 1)
            self.assertFalse(app.state.workers.online())
            os.environ["DOCGEMS_EXPIRE_DAYS"] = "2"
            os.utime(self.target, (1, 1))
            self.assertEqual(lifecycle.run(self.base)["expired"], 1)
            self.assertTrue(self.target.exists())
            lifecycle.run(self.base, apply=True)
            self.assertFalse(self.target.exists())
            self.assertFalse(pipeline.store.manifest.exists())
            self.assertEqual(len(list(storage.trash(self.root))), 1)

    def test_claims_fairness_and_restart(self):
        path = Path("queue")
        queue = Queue(path=path)
        for i in range(32):
            queue.push(str(i), str(i%4), "default", "user")
        queue.change("28", "prioritize")
        with ThreadPoolExecutor(8) as pool:
            claimed = list(filter(None, pool.map(lambda _: queue.claim(), range(12))))
        self.assertEqual(len(set(row["owner"] for row in claimed)), 4)
        self.assertEqual(len(claimed), 4)
        self.assertIn("28", [row["id"] for row in claimed])
        with self.assertRaises(HTTPException):
            queue.change("8", "cancel", "other", "default")
        queue.change("8", "cancel")
        with queue.transaction(True) as execute:
            execute("UPDATE jobs_table SET updated=0 WHERE state='running'")
        restarted = Queue(path=path)
        self.assertTrue(restarted.claim())
        self.assertFalse(queue.update(claimed[0], "complete"))

    def test_retry_and_dead_letter(self):
        queue = Queue(path=Path("queue"))
        queue.push("job", "user", "default", "user")
        row = queue.claim()
        queue.failure(row, True, 503)
        self.assertIsNone(queue.claim())
        self.assertGreater(queue.history()[0]["due"], time.time())
        with queue.transaction(True) as execute:
            execute("UPDATE jobs_table SET due=0")
        queue.failure(queue.claim(), False, 403)
        self.assertEqual(queue.history()[0]["state"], "dead")
        queue.change("job", "retry")
        self.assertEqual(queue.claim()["attempts"], 1)

    def test_worker_recovers_and_rejects_tampering(self):
        pipeline = SimpleNamespace(index=lambda *a, **k: None, last_index_stats={"embedded": 1})
        workers = Workers(None, self.root, pipeline)
        staged = crypto.stage_file(self.root, self.target, Path("."), BytesIO(b"sample"), self.ring)
        workers.submit(self.root, pipeline, "local", revision({}), {self.target: staged})
        restarted = Workers(None, self.root, pipeline)
        restarted.process(restarted.queue.claim())
        self.assertEqual(workers.queue.history()[0]["state"], "complete")
        job = workers.submit(self.root, pipeline, "local", revision(sources(self.root)), {self.target: staged})
        (self.root / (".upload-job-"+job["id"]) / "job").write_bytes(b"invalid")
        restarted.process(restarted.queue.claim())
        self.assertNotEqual(workers.queue.history()[0]["state"], "complete")

    def test_resumable_transfer_and_isolation(self):
        raw = os.urandom(BLOCK+11)
        def send(actor, offset):
            block = raw[offset:offset+BLOCK]
            part = UploadFile(BytesIO(block), filename="sample.txt", size=len(block))
            return receive(self.root, actor, [("files", part)], dict(file=len(raw), batch=len(raw)),
                           hashlib.sha256(raw).hexdigest(), offset, len(raw))
        self.assertEqual(send("a", 0), {"offset": BLOCK})
        with self.assertRaises(HTTPException):
            send("b", BLOCK)
        self.assertEqual(send("a", 0), {"offset": BLOCK})
        self.assertEqual(send("a", BLOCK)[0][1].file.read(), raw)

    def test_recycle_and_retention(self):
        staged = crypto.stage_file(self.root, self.target, Path("."), BytesIO(b"sample"), self.ring)
        item = storage.recycle(self.root, self.target, staged)
        staged.unlink()
        path, restored = storage.undelete(self.root, item, Path("."))
        self.assertEqual(path, self.target)
        identity = crypto.library_id(self.root, self.ring)
        self.assertEqual(crypto.unlock(restored.read_bytes(), crypto.context(self.root, path, identity), self.ring), b"sample")
        with patch("time.time", return_value=time.time()+90000):
            self.assertEqual(lifecycle.run(self.base)["reclaimable"], 1)
            self.assertTrue(list(storage.trash(self.root)))
            lifecycle.run(self.base, apply=True)
        self.assertFalse(list(storage.trash(self.root)))

    def test_replica_migration_integrity_and_pruning(self):
        os.environ.update(DOCGEMS_DOCUMENT_STORE="oci", DOCGEMS_DOCUMENT_BUCKET="lab",
                          DOCGEMS_OBJECT_PREFIX="lab")
        items = {}
        class Client:
            def put_object(self, ns, bucket, name, put_object_body):
                items[name] = put_object_body
            def get_object(self, ns, bucket, name):
                return SimpleNamespace(data=SimpleNamespace(content=items[name]))
            def list_objects(self, *args, **kwargs):
                old = datetime.fromtimestamp(1, timezone.utc)
                return SimpleNamespace(data=SimpleNamespace(next_start_with=None,
                    objects=[SimpleNamespace(name=name, time_created=old) for name in items]))
            def delete_object(self, ns, bucket, name):
                del items[name]
        store = storage.Objects(Client(), "ns")
        crypto.stage_file(self.root, self.target, Path("."), BytesIO(b"sample"), self.ring).replace(self.target)
        lifecycle.run(self.base, store, apply=True, migrate=True)
        key = next(iter(items))
        self.assertNotIn("sample", key)
        self.assertNotIn(b"sample", items[key])
        self.assertEqual(store.read(self.root, self.target).read(), b"sample")
        items[key[:-64]+"0"*64] = b"orphan"
        items["other/documents/"+key.split("/documents/")[1]] = b"other"
        self.assertEqual(lifecycle.run(self.base, store, apply=True, prune=True)["pruned"], 1)
        self.assertEqual(len(items), 2)
        items[key] = b"changed"
        with self.assertRaises(RuntimeError):
            store.read(self.root, self.target)
