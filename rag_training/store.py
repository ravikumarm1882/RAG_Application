import json
import logging
import math
import os
import re
from collections import Counter, OrderedDict
from copy import deepcopy
from contextlib import contextmanager
from shutil import rmtree
from uuid import UUID, uuid4

import portalocker
from qdrant_client import QdrantClient, models

from .runtime import check_time, event, remaining, stage
from .search_index import SearchIndex


# qdrant-client 1.20.0 probes SQLite with a context manager that does not
# close its temporary connection. CPython 3.11+ exposes the same runtime mode.
import sys
if sys.version_info >= (3, 11):
    import sqlite3
    from qdrant_client.local.persistence import CollectionPersistence
    if CollectionPersistence.CHECK_SAME_THREAD is None:
        CollectionPersistence.CHECK_SAME_THREAD = sqlite3.threadsafety != 3

COLLECTION = "passages"
FORMAT_VERSION = 1
PAYLOAD_FIELDS = ("file", "start", "end", "text")
METADATA_FIELDS = ("chunk_size", "source_hash", "page", "section", "parent_id", "parent_start", "parent_end", "chunk_id",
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


def bm25_search(client, question, limit, scope=None):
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
            collection_name=COLLECTION, offset=offset, limit=BATCH_SIZE, scroll_filter=scope,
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
    """Publish local metadata and one isolated embedded or cloud vector generation."""

    def __init__(self, path, embedding_model, cache_size=0):
        self.path = path
        self.embedding_model = embedding_model
        self.manifest = path / "active.json"
        self.cloud = None
        self.cache_size = cache_size
        self._library_metadata = None
        self._queries = OrderedDict()
        self._results = OrderedDict()
        self._generation = None
        self._index = None
        self.hnsw = os.getenv("DOCGEMS_HNSW") == "1"

    def _remember(self, cache, key, value):
        if self.cache_size:
            cache[key] = deepcopy(value)
            if len(cache) > self.cache_size:
                cache.popitem(last=False)

    def generation(self):
        active = self._active()
        return active["generation"] if active else None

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
        if active.get("cloud") != (self.cloud.binding if self.cloud else None):
            raise RuntimeError("Index storage differs from configuration. Run the offline vector migration.")
        return active

    def _reader(self, active, files=None):
        folder = self.path / active["generation"]
        if self.cloud:
            from .vector_cloud import Reader
            return Reader(self.cloud, folder, active, files)
        return QdrantClient(path=str(folder))

    def _retire(self, active):
        folder = self.path / active["generation"]
        if self.cloud:
            try:
                self.cloud.remove(active)
            except RuntimeError:
                if self.cloud.path != self.path:
                    # Imported indexes may be staged in a short-lived directory.
                    from .vector_migrate import retain_import
                    retain_import(self.cloud.path, active)
                logging.getLogger(__name__).error("Cloud cleanup pending. Run vector maintenance offline.")
                return
        rmtree(folder, ignore_errors=True)

    @contextmanager
    def _lock(self):
        try:
            with portalocker.Lock(self.path / ".index.lock", timeout=min(5, max(0, remaining()))):
                check_time()
                yield
        except portalocker.exceptions.LockException as error:
            raise RuntimeError("The local Qdrant index is busy. Retry when the other operation finishes.") from error

    def snapshot(self, *, rebuild=False, with_vectors=True):
        """Read one consistent generation, then release the lock before embedding."""
        self.path.mkdir(parents=True, exist_ok=True)
        with self._lock():
            active = self._active()
            if not active:
                return None, []
            generation = active["generation"]
            if (rebuild or active.get("model") != self.embedding_model
                    or active.get("version") != FORMAT_VERSION):
                return generation, []
            database = self.path / generation
            if not database.is_dir():
                if self.cloud:
                    raise RuntimeError("Local cloud metadata missing. Restore a backup or rebuild.")
                return generation, []
            client = self._reader(active)
            try:
                offset = None
                points = []
                while True:
                    batch, offset = client.scroll(
                        collection_name=COLLECTION, offset=offset, limit=BATCH_SIZE,
                        with_payload=True, with_vectors=with_vectors,
                    )
                    points.extend(batch)
                    if offset is None:
                        return generation, points
            finally:
                client.close()

    def replace(self, chunks, *, only_if_empty=False, expected_generation=None, unchanged=False, source=None):
        self.path.mkdir(parents=True, exist_ok=True)
        # Build a private generation while readers continue using the previous one.
        generation = uuid4().hex
        database = self.path / generation
        temporary = self.path / f"{generation}.tmp"
        published = False
        source = source or self
        if source.path != self.path:
            raise ValueError("Index migration requires the same directory.")
        active = None
        try:
            if not unchanged:
                active = {
                    "version": FORMAT_VERSION,
                    "generation": generation,
                    "model": self.embedding_model,
                    "dimensions": len(chunks[0]["vector"]),
                    "count": len(chunks),
                }
                if self.cloud:
                    active["cloud"] = self.cloud.binding
                    payloads = [{f:c[f] for f in (*PAYLOAD_FIELDS,*METADATA_FIELDS) if f in c} for c in chunks]
                    self.cloud.publish(database, active, chunks, payloads)
                else:
                    self._write_database(database, chunks)
                temporary.write_text(json.dumps(active), encoding="utf-8")
                if source is not self:
                    self._verify_transfer(active, chunks)
            with self._lock():
                previous = source._active()
                if only_if_empty and previous:
                    raise RuntimeError("A Qdrant index already exists. Use index to rebuild it.")
                if expected_generation and (not previous or previous["generation"] != expected_generation):
                    raise RuntimeError("Index changed during indexing. Retry with the latest generation.")
                if unchanged:
                    return
                temporary.replace(self.manifest)
                self._library_metadata = None
                published = True
            if previous:
                source._retire(previous)
        finally:
            if not published and not unchanged:
                temporary.unlink(missing_ok=True)
                if active and database.exists():
                    self._retire(active)

    def _verify_transfer(self, active, chunks):
        client = self._reader(active)
        try:
            for start in range(0,len(chunks),BATCH_SIZE):
                ids = list(range(start,min(start+BATCH_SIZE,len(chunks))))
                points = client.retrieve(collection_name=COLLECTION, ids=ids, with_vectors=True, with_payload=True)
                if {p.id for p in points} != set(ids):
                    raise RuntimeError("Incomplete vector migration.")
                for point in points:
                    chunk = chunks[point.id]
                    if point.payload != {k:v for k,v in chunk.items() if k!="vector"} or len(point.vector)!=len(chunk["vector"]):
                        raise RuntimeError("Vector migration metadata mismatch.")
                    if not all(math.isclose(a,b,abs_tol=1e-5,rel_tol=1e-4) for a,b in zip(point.vector,chunk["vector"])):
                        raise RuntimeError("Vector migration mismatch.")
        finally:
            client.close()

    def clear(self):
        """Unpublish the last document under the same lock used by readers."""
        self.path.mkdir(parents=True, exist_ok=True)
        with self._lock():
            active = self._active()
            if active:
                if self.cloud:
                    self.cloud.remove(active)
                self.manifest.unlink()
            self._library_metadata = None
            self._queries.clear()
            self._results.clear()
            self._generation = None
            self._index = None
        if active:
            rmtree(self.path / active["generation"], ignore_errors=True)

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

    def ready(self):
        """Check active index compatibility without invoking an AI model."""
        if not self.path.is_dir():
            return False
        with self._lock():
            active = self._search_index()
            if self.cloud:
                from .vector_cloud import connection
                self._reader(active)
                with connection(self.cloud.config) as client:
                    return self.cloud.count(client, active) == active["count"] > 0
            client = QdrantClient(path=str(self.path / active["generation"]))
            try:
                return client.count(collection_name=COLLECTION, exact=True).count > 0
            finally:
                client.close()

    def _search_index(self):
        active = self._active()
        if not active:
            raise RuntimeError("Index missing. Run index or migrate-index first.")
        if active.get("version") != FORMAT_VERSION or active.get("model") != self.embedding_model:
            raise RuntimeError("Index format or embedding model changed. Rebuild the index.")
        if not (self.path / active["generation"]).is_dir():
            raise RuntimeError("Qdrant index files are missing. Rebuild the index.")
        if active["generation"] != self._generation:
            self._index = None
            self._queries.clear()
            self._results.clear()
            self._generation = active["generation"]
        return active

    def _load_index(self, database):
        client = QdrantClient(path=str(database))
        try:
            points, offset = [], None
            while True:
                check_time()
                batch, offset = client.scroll(collection_name=COLLECTION, offset=offset,
                                              limit=BATCH_SIZE, with_vectors=True, with_payload=True)
                points.extend(batch)
                if offset is None:
                    break
        finally:
            client.close()
        return SearchIndex(points, self.hnsw and len(points) >= 1000)

    def search(self, embed_query, limit, *, question, mode, include_vectors=False, files=None):
        if mode not in RETRIEVAL_MODES:
            raise ValueError("Unknown retrieval mode.")
        scope = None
        if files is not None:
            if not files:
                raise ValueError("Choose at least one document.")
            scope = models.Filter(must=[models.FieldCondition(key="file", match=models.MatchAny(any=list(files)))])
        depth = max(20, limit) if mode == "hybrid" else limit
        missing = "Index missing. Run index or migrate-index first."
        if not self.path.is_dir():
            raise RuntimeError(missing)
        with self._lock():
            self._search_index()
            key = (question, mode, limit, include_vectors, tuple(sorted(files)) if files else None)
            if key in self._results:
                event("cache_hit", cache="candidates")
                self._results.move_to_end(key)
                return deepcopy(self._results[key])
            vector = None
            if mode != "bm25" and question in self._queries:
                event("cache_hit", cache="query")
                self._queries.move_to_end(question)
                vector = self._queries[question]
        # Provider retries and sleeps must never hold the Qdrant file lock.
        if mode != "bm25" and vector is None:
            try:
                with stage("embedding"):
                    vector = embed_query()
            except (RuntimeError, OSError, ValueError) as error:
                check_time()
                if mode == "dense":
                    raise
                if not event("fallback", reason="embedding_failure", method="bm25"):
                    logging.getLogger(__name__).warning(
                        "Query embedding failed (%s). Using BM25.", type(error).__name__
                    )
        check_time()
        with self._lock():
            active = self._search_index()
            database = self.path / active["generation"]
            if vector is not None and len(vector) != active.get("dimensions"):
                raise RuntimeError("Embedding dimensions changed. Rebuild the index.")
            if vector is not None and question not in self._queries:
                self._remember(self._queries, question, vector)
            index = client = None
            if self.cloud:
                client = self._reader(active, files)
            elif self.cache_size and (self.hnsw or active.get("count", 5001) <= 5000):
                if self._index is None:
                    self._index = self._load_index(database)
                index = self._index
                selected = index.scope(files)
            else:
                client = QdrantClient(path=str(database))
            try:
                dense = []
                if vector is not None:
                    with stage("dense"):
                        if index is not None:
                            dense = index.dense(vector, depth, selected)
                        else:
                            dense = client.query_points(
                                collection_name=COLLECTION, query=vector, limit=depth, query_filter=scope,
                                with_payload=True, with_vectors=False,
                            ).points
                ranked = dense
                if vector is not None and not dense and mode != "dense":
                    event("fallback", reason="empty_dense", method="bm25")
                if mode == "hybrid" or (mode != "dense" and not dense):
                    with stage("lexical"):
                        lexical = (index.lexical(question, depth, selected) if index is not None
                                   else bm25_search(client, question, depth, scope))
                    ranked = reciprocal_rank_fusion(dense, lexical, limit) if dense else lexical
                ranked = ranked[:limit]
                if include_vectors and ranked:
                    if index is not None:
                        vectors = {p.id: index.matrix[index.rows[p.id]].tolist() for p in ranked}
                    else:
                        records = client.retrieve(
                            collection_name=COLLECTION, ids=[p.id for p in ranked],
                            with_payload=False, with_vectors=True,
                        )
                        vectors = {p.id: p.vector for p in records}
                    results = [dict(p.payload, vector=vectors[p.id]) for p in ranked]
                else:
                    results = [point.payload for point in ranked]
                if mode == "bm25" or dense:
                    self._remember(self._results, key, results)
                return deepcopy(results) if index is not None else results
            finally:
                if client is not None:
                    client.close()
