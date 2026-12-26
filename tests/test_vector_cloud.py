"""Exercise real Qdrant operations with a shared in-memory cluster. No external API."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from qdrant_client import QdrantClient

from rag_training.pipeline import RAGPipeline
from rag_training.vector_cloud import bind, Config, CLOUD, backend, validate
from rag_training.vector_migrate import cleanup, purge_owner, transfer


class VectorCloudTests(TestCase):
    def setUp(self):
        env = dict(QDRANT_URL="https://synthetic.cloud.qdrant.io:6333", QDRANT_API_KEY="fake-secret",
                   DOCGEMS_QDRANT_NAMESPACE="fixture", DOCGEMS_VECTOR_STORE=CLOUD,
                   DOCGEMS_ALLOW_REMOTE_VECTORS="true")
        config = patch.dict(os.environ, env, clear=True)
        config.start()
        self.addCleanup(config.stop)
        Path(".rag").mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir=".rag")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = QdrantClient(":memory:")
        self.addCleanup(self.db.close)
        for mock in (patch.object(Config,"connect",return_value=self.db),patch.object(self.db,"close")):
            mock.start()
            self.addCleanup(mock.stop)

    def pipeline(self, path, cloud=True):
        rag = RAGPipeline(path, embedder=lambda text:[1.,0.] if "blue" in text else [0.,1.],
                          embedding_model="test")
        return bind(rag) if cloud else rag

    def seed(self, path, color, cloud=True):
        docs = path/"documents"
        docs.mkdir(parents=True)
        (docs/"private.txt").write_text("The policy is "+color+".")
        rag = self.pipeline(path, cloud)
        rag.index(docs)
        return rag

    def test_consent_and_endpoint(self):
        self.assertNotIn("fake-secret",repr(Config.read()))
        for key,value in (("DOCGEMS_ALLOW_REMOTE_VECTORS","false"),("QDRANT_API_KEY",""),
                          ("QDRANT_URL","http://example.cloud.qdrant.io"),
                          ("QDRANT_URL","https://example.cloud.qdrant.io.other.example"),
                          ("DOCGEMS_VECTOR_STORE","cloud")):
            with patch.dict(os.environ,{key:value}),self.assertRaises(ValueError):
                validate()
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(backend(),"embedded")
            self.assertIsNone(bind(self.pipeline(self.root,False)).store.cloud)

    def test_isolation_and_deletion(self):
        first = self.root/"org-a"
        second = first/"workspaces"/str(uuid4())
        other = self.root/"org-b"
        a = self.seed(first,"blue")
        b = self.seed(second,"green")
        c = self.seed(other,"yellow")
        points,_ = self.db.scroll("fixture_passages_2")
        self.assertEqual(len(points),3)
        self.assertTrue(all(set(p.payload)=={"scope"} for p in points))
        self.assertEqual(len({p.payload["scope"] for p in points}),3)
        for mode in ("dense","bm25","hybrid","fallback"):
            self.assertIn("blue",str(a.retrieve("policy",mode=mode)))
            self.assertNotIn("blue",str(b.retrieve("policy",mode=mode)))
        self.assertTrue(a.store.ready())
        self.assertEqual(len(b.store.snapshot()[1]),1)
        a.store.clear()
        self.assertEqual(self.db.count("fixture_passages_2").count,2)
        purge_owner(first)
        self.assertEqual(self.db.count("fixture_passages_2").count,1)
        self.assertTrue(c.store.ready())

    def test_incremental_and_selected_files(self):
        rag = self.seed(self.root,"blue")
        docs = self.root/"documents"
        (docs/"other.txt").write_text("The second policy is red.")
        rag.index(docs)
        self.assertEqual(self.db.count("fixture_passages_2").count,2)
        rag.index(docs)
        self.assertTrue(rag.last_index_stats["unchanged"])
        for mode in ("dense","hybrid","bm25"):
            result = rag.store.search(lambda:[1.,0.],10,question="policy",mode=mode,
                                      files=["other.txt"],include_vectors=True)
            self.assertEqual([r["file"] for r in result],["other.txt"])
            self.assertEqual(result[0]["vector"],[0.,1.])
        (docs/"private.txt").unlink()
        rag.index(docs)
        self.assertEqual(self.db.count("fixture_passages_2").count,1)
        self.assertNotIn("blue",str(rag.retrieve("policy")))

    def test_legacy_embedded_manifest_without_count(self):
        rag = self.seed(self.root,"blue",False)
        manifest = rag.store.manifest
        legacy = json.loads(manifest.read_text())
        del legacy["count"]
        manifest.write_text(json.dumps(legacy))
        original = manifest.read_bytes()
        with patch.object(Config,"connect",side_effect=AssertionError("preview contacted cloud")):
            self.assertEqual(transfer(self.root,CLOUD),1)
        self.assertEqual(manifest.read_bytes(),original)
        self.assertEqual(transfer(self.root,CLOUD,apply=True),1)
        self.assertIn("blue",str(self.pipeline(self.root).retrieve("policy")))
        self.assertEqual(transfer(self.root,"embedded",apply=True),1)
        self.assertEqual(json.loads(manifest.read_text())["count"],1)

    def test_migration_rollback(self):
        rag = self.seed(self.root,"blue",False)
        self.assertEqual(transfer(self.root,CLOUD),1)
        self.assertFalse(self.db.get_collections().collections)
        self.assertEqual(transfer(self.root,CLOUD,apply=True),1)
        self.assertEqual(transfer(self.root,CLOUD,apply=True),0)
        with self.assertRaises(RuntimeError):
            rag.store.ready()
        remote = self.pipeline(self.root)
        self.assertIn("blue",str(remote.retrieve("policy")))
        with patch.dict(os.environ,{"DOCGEMS_QDRANT_NAMESPACE":"different"}),self.assertRaises(RuntimeError):
            self.pipeline(self.root).store.ready()
        self.assertEqual(transfer(self.root,"embedded",apply=True),1)
        self.assertIn("blue",str(rag.retrieve("policy")))
        self.assertEqual(self.db.count("fixture_passages_2").count,0)

    def test_failed_publish_preserves_generation_and_retry(self):
        rag = self.seed(self.root,"blue")
        old = rag.store.generation()
        (self.root/"documents"/"private.txt").write_text("The policy is green.")
        with patch.object(self.db,"upsert",side_effect=RuntimeError("fake-secret")):
            with self.assertRaises(RuntimeError) as error:
                rag.index(self.root/"documents")
        self.assertNotIn("fake-secret",str(error.exception))
        self.assertEqual(rag.store.generation(),old)
        with patch.object(self.db,"delete",side_effect=RuntimeError()),self.assertLogs("rag_training.store"):
            rag.index(self.root/"documents")
        self.assertEqual(cleanup(self.root,apply=True),1)
        self.assertEqual(self.db.count("fixture_passages_2").count,1)
        self.assertIn("green",str(rag.retrieve("policy")))

    def test_cloud_api_and_disclosure(self):
        from fastapi.testclient import TestClient
        from rag_training.api import create_app
        key="x"*40
        path=self.root/"web"
        self.seed(path,"blue")
        with patch.dict(os.environ,{"APP_ENV":"api","RAG_API_KEY":key}),patch(
                "rag_training.api.load_dotenv"),patch("rag_training.api.RAGPipeline",
                side_effect=lambda **kw:self.pipeline(path,False)):
            with TestClient(create_app()) as client:
                page=client.get("/").text
                self.assertIn('data-vector-cloud="true"',page)
                self.assertNotIn("fake-secret",page)
                self.assertNotIn("synthetic.cloud",page)
                headers={"Authorization":"Bearer "+key}
                self.assertEqual(client.get("/ready",headers=headers).status_code,200)
                r=client.post("/v1/retrieve",headers=headers,json={"question":"policy"})
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn("blue",r.text)

    def test_import_cleanup(self):
        from rag_training.vector_migrate import pending_imports
        stage = self.root/"temporary"
        target = self.root/"workspaces"/str(uuid4())
        rag = bind(self.pipeline(stage,False),target)
        docs = stage/"documents"
        docs.mkdir(parents=True)
        (docs/"policy.txt").write_text("Temporary policy")
        with patch.object(self.db,"count",side_effect=RuntimeError()),patch.object(
                self.db,"delete",side_effect=RuntimeError()),self.assertLogs("rag_training.store"):
            with self.assertRaises(RuntimeError):
                rag.index(docs)
        self.assertEqual(pending_imports(self.root,True),1)
        self.assertEqual(self.db.count("fixture_passages_2").count,0)

    def test_moved_manifest_rejected(self):
        rag = self.seed(self.root,"blue")
        target = self.root/"other"
        target.mkdir()
        (target/"active.json").write_bytes(rag.store.manifest.read_bytes())
        with self.assertRaises(RuntimeError):
            self.pipeline(target).store.clear()
        self.assertTrue(rag.store.ready())
