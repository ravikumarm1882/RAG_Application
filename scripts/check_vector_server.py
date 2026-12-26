"""Smoke test against a disposable Qdrant service on a CI loopback port."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
import os
import time

from qdrant_client import QdrantClient
from rag_training.pipeline import RAGPipeline
from rag_training.vector_cloud import Config, Remote
from rag_training.vector_migrate import cleanup


def main():
    port = int(os.environ["DOCGEMS_TEST_QDRANT_PORT"])
    # Fixed loopback host. No real cluster credentials or files involved.
    url = f"http://127.0.0.1:{port}"
    def connect(self):
        return QdrantClient(url=url,timeout=5,check_compatibility=False,trust_env=False)

    config = Config(url,"test_"+uuid4().hex,"")
    for attempt in range(30):
        try:
            client = connect(config)
            try:
                client.get_collections()
            finally:
                client.close()
            break
        except Exception:
            if attempt==29:
                raise
            time.sleep(1)
    Path(".rag").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=".rag") as tmp, patch.object(Config,"connect",connect):
        indexes = []
        for name in ("first","second"):
            root = Path(tmp)/name
            docs = root/"documents"
            docs.mkdir(parents=True)
            (docs/"policy.txt").write_text(name+" policy")
            (docs/"extra.txt").write_text("extra policy")
            rag = RAGPipeline(root,embedder=lambda text:[1.,0.],embedding_model="test")
            rag.store.cloud = Remote(config,root)
            indexes.append(rag)
            rag.index(docs)
        for name,rag in zip(("first","second"),indexes):
            assert rag.store.ready()
            assert len(rag.store.snapshot()[1])==2
            hits = rag.store.search(lambda:[1.,0.],4,mode="hybrid",question="policy",
                                    files=["policy.txt"],include_vectors=True)
            assert len(hits)==1 and hits[0]["text"]==name+" policy"
            assert hits[0]["vector"]==[1.,0.]
            rag.store.clear()
            assert not cleanup(rag.index_path)
        client = connect(config)
        try:
            assert client.count(config.namespace+"_passages_2",exact=True).count==0
        finally:
            client.close()


if __name__=="__main__":
    main()
