import json
from contextlib import contextmanager
from shutil import rmtree
from uuid import UUID, uuid4

import portalocker
from qdrant_client import QdrantClient, models


COLLECTION = "passages"
FORMAT_VERSION = 1
PAYLOAD_FIELDS = ("file", "start", "end", "text")
BATCH_SIZE = 128


class QdrantStore:
    """Persist passage vectors and citation metadata in embedded Qdrant."""

    def __init__(self, path, embedding_model):
        self.path = path
        self.embedding_model = embedding_model
        self.manifest = path / "active.json"

    def _active(self):
        try:
            active = json.loads(self.manifest.read_text(encoding="utf-8"))
            generation = active["generation"]
            if UUID(generation).hex != generation:
                raise ValueError("Invalid generation.")
        except FileNotFoundError:
            return None
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise RuntimeError("Invalid Qdrant index manifest.") from error
        return active

    @contextmanager
    def _lock(self):
        try:
            with portalocker.Lock(self.path / ".index.lock", timeout=5):
                yield
        except portalocker.exceptions.LockException as error:
            raise RuntimeError("The local Qdrant index is busy. Retry when the other operation finishes.") from error

    def replace(self, chunks, *, only_if_empty=False):
        self.path.mkdir(parents=True, exist_ok=True)
        with self._lock():
            previous = self._active()
            if only_if_empty and previous:
                raise RuntimeError("A Qdrant index already exists. Use index to rebuild it.")
            generation = uuid4().hex
            database = self.path / generation
            temporary = self.path / f"{generation}.tmp"
            try:
                self._write_database(database, chunks)
                temporary.write_text(json.dumps({
                    "version": FORMAT_VERSION,
                    "generation": generation,
                    "model": self.embedding_model,
                    "dimensions": len(chunks[0]["vector"]),
                }), encoding="utf-8")
                temporary.replace(self.manifest)
            except Exception:
                temporary.unlink(missing_ok=True)
                rmtree(database, ignore_errors=True)
                raise
            if previous:
                rmtree(self.path / previous["generation"], ignore_errors=True)

    def _write_database(self, database, chunks):
        client = QdrantClient(path=str(database))
        try:
            client.create_collection(
                collection_name=COLLECTION,
                vectors_config=models.VectorParams(
                    size=len(chunks[0]["vector"]), distance=models.Distance.COSINE,
                ),
            )
            for offset in range(0, len(chunks), BATCH_SIZE):
                points = [
                    models.PointStruct(
                        id=number,
                        vector=chunk["vector"],
                        payload={field: chunk[field] for field in PAYLOAD_FIELDS},
                    )
                    for number, chunk in enumerate(chunks[offset:offset + BATCH_SIZE], offset)
                ]
                client.upsert(collection_name=COLLECTION, points=points, wait=True)
        finally:
            client.close()

    def search(self, embed_query, limit):
        missing = "Index missing. Run index or migrate-index first."
        if not self.path.is_dir():
            raise RuntimeError(missing)
        with self._lock():
            active = self._active()
            if not active:
                raise RuntimeError(missing)
            if active.get("version") != FORMAT_VERSION or active.get("model") != self.embedding_model:
                raise RuntimeError("Index format or embedding model changed. Rebuild the index.")
            vector = embed_query()
            if len(vector) != active.get("dimensions"):
                raise RuntimeError("Embedding dimensions changed. Rebuild the index.")
            database = self.path / active["generation"]
            if not database.is_dir():
                raise RuntimeError("Qdrant index files are missing. Rebuild the index.")
            client = QdrantClient(path=str(database))
            try:
                result = client.query_points(
                    collection_name=COLLECTION, query=vector, limit=limit,
                    with_payload=True, with_vectors=False,
                )
                return [point.payload for point in result.points]
            finally:
                client.close()
