import json
import logging
import math
import re
from collections import Counter
from contextlib import contextmanager
from shutil import rmtree
from uuid import UUID, uuid4

import portalocker
from qdrant_client import QdrantClient, models


COLLECTION = "passages"
FORMAT_VERSION = 1
PAYLOAD_FIELDS = ("file", "start", "end", "text")
METADATA_FIELDS = ("section", "parent_id", "parent_start", "parent_end", "chunk_id",
                   "child_index", "document_version", "content_hash")
BATCH_SIZE = 128
RETRIEVAL_MODES = ("bm25", "dense", "fallback", "hybrid")


def reciprocal_rank_fusion(dense, lexical, limit):
    """Fuse unique Qdrant points from one generation. Dense order breaks ties."""
    scores = Counter()
    points = {}
    for ranking in (dense, lexical):
        for rank, point in enumerate(ranking, 1):
            points.setdefault(point.id, point)
            scores[point.id] += 1 / (60 + rank)
    return [points[key] for key, _ in scores.most_common(limit)]


def bm25_search(client, question, limit):
    """Score matching passages in the active local collection."""
    terms = set(re.findall(r"\w+", question.casefold()))
    if not terms:
        return []
    matches = []
    frequencies = Counter()
    count = total_length = 0
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=COLLECTION, offset=offset, limit=BATCH_SIZE,
            with_payload=True, with_vectors=False,
        )
        for point in points:
            tokens = re.findall(r"\w+", point.payload["text"].casefold())
            count += 1
            total_length += len(tokens)
            hits = Counter(token for token in tokens if token in terms)
            if hits:
                frequencies.update(hits.keys())
                matches.append((point, len(tokens), hits))
        if offset is None:
            break
    if not matches:
        return []

    average = total_length / count
    idf = {term: math.log((count + 1) / (df + 0.5)) for term, df in frequencies.items()}
    k1, b = 1.5, 0.75

    def score(match):
        _, length, hits = match
        penalty = k1 * (1 - b + b * length / average)
        return sum(idf[t] * n * (k1 + 1) / (n + penalty) for t, n in hits.items())

    matches.sort(key=score, reverse=True)
    return [point for point, _, _ in matches[:limit]]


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
                        payload={
                            **{field: chunk[field] for field in PAYLOAD_FIELDS},
                            **{field: chunk[field] for field in METADATA_FIELDS if field in chunk},
                        },
                    )
                    for number, chunk in enumerate(chunks[offset:offset + BATCH_SIZE], offset)
                ]
                client.upsert(collection_name=COLLECTION, points=points, wait=True)
        finally:
            client.close()

    def search(self, embed_query, limit, *, question, mode, include_vectors=False):
        if mode not in RETRIEVAL_MODES:
            raise ValueError("Unknown retrieval mode.")
        depth = max(20, limit) if mode == "hybrid" else limit
        missing = "Index missing. Run index or migrate-index first."
        if not self.path.is_dir():
            raise RuntimeError(missing)
        with self._lock():
            active = self._active()
            if not active:
                raise RuntimeError(missing)
            if active.get("version") != FORMAT_VERSION or active.get("model") != self.embedding_model:
                raise RuntimeError("Index format or embedding model changed. Rebuild the index.")
            try:
                vector = None if mode == "bm25" else embed_query()
            except (RuntimeError, OSError, ValueError) as error:
                if mode == "dense":
                    raise
                logging.getLogger(__name__).warning(
                    "Query embedding failed (%s). Using BM25.", type(error).__name__
                )
                vector = None
            if vector is not None and len(vector) != active.get("dimensions"):
                raise RuntimeError("Embedding dimensions changed. Rebuild the index.")
            database = self.path / active["generation"]
            if not database.is_dir():
                raise RuntimeError("Qdrant index files are missing. Rebuild the index.")
            client = QdrantClient(path=str(database))
            try:
                dense = []
                if vector is not None:
                    dense = client.query_points(
                        collection_name=COLLECTION, query=vector, limit=depth,
                        with_payload=True, with_vectors=False,
                    ).points
                ranked = dense
                if mode == "hybrid" or (mode != "dense" and not dense):
                    lexical = bm25_search(client, question, depth)
                    ranked = reciprocal_rank_fusion(dense, lexical, limit) if dense else lexical
                ranked = ranked[:limit]
                if include_vectors and ranked:
                    records = client.retrieve(
                        collection_name=COLLECTION, ids=[p.id for p in ranked],
                        with_payload=False, with_vectors=True,
                    )
                    vectors = {p.id: p.vector for p in records}
                    return [dict(p.payload, vector=vectors[p.id]) for p in ranked]
                return [point.payload for point in ranked]
            finally:
                client.close()
