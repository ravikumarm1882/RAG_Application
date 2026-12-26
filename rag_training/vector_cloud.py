"""Optional vector-only Qdrant transport. Passage metadata never enters the remote payload."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import json
import logging
import math
import os
from pathlib import Path
import re
from types import SimpleNamespace
from uuid import UUID, uuid5

from qdrant_client import QdrantClient, models

from .runtime import check_time

CLOUD = "qdrant-cloud"
BATCH = 64


def backend():
    name = os.getenv("DOCGEMS_VECTOR_STORE", "embedded").strip().lower()
    if name not in ("embedded", CLOUD):
        raise ValueError("DOCGEMS_VECTOR_STORE must be embedded or qdrant-cloud.")
    return name


@dataclass(frozen=True)
class Config:
    url: str
    namespace: str
    key: str = field(repr=False)
    timeout: int = 10

    @classmethod
    def read(cls):
        url = os.getenv("QDRANT_URL", "").strip().rstrip("/")
        prefix = os.getenv("DOCGEMS_QDRANT_NAMESPACE", "")
        key = os.getenv("QDRANT_API_KEY", "")
        if os.getenv("DOCGEMS_ALLOW_REMOTE_VECTORS") != "true":
            raise ValueError("Remote vector storage requires DOCGEMS_ALLOW_REMOTE_VECTORS=true.")
        if not re.fullmatch(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)*\.cloud\.qdrant\.io(?::6333|:443)?", url):
            raise ValueError("Set QDRANT_URL to the HTTPS Qdrant Cloud cluster endpoint.")
        if not re.fullmatch(r"[a-z][a-z0-9_]{2,39}", prefix):
            raise ValueError("Set a unique DOCGEMS_QDRANT_NAMESPACE for this deployment.")
        if not re.fullmatch(r"[!-~]{8,2048}", key):
            raise ValueError("Set a server-only QDRANT_API_KEY.")
        timeout = os.getenv("DOCGEMS_QDRANT_TIMEOUT", "10")
        if not timeout.isdecimal() or not 1 <= int(timeout) <= 60:
            raise ValueError("DOCGEMS_QDRANT_TIMEOUT must be between 1 and 60 seconds.")
        return cls(url, prefix, key, int(timeout))

    def connect(self):
        return QdrantClient(url=self.url, api_key=self.key, timeout=self.timeout,
                            check_compatibility=False, trust_env=False, follow_redirects=False)


@contextmanager
def connection(config):
    try:
        client = config.connect()
        try:
            yield client
        finally:
            client.close()
    except Exception:
        # Never forward transport details, payloads, credentials or URLs into UI/logs.
        raise RuntimeError("Qdrant Cloud operation failed. Check connectivity, permissions and capacity.") from None


def validate(probe=False):
    if backend() == CLOUD:
        config = Config.read()
        if probe:
            with connection(config) as client:
                client.get_collections()
    return True


def bind(pipeline, identity=None):
    if backend() == CLOUD:
        pipeline.store.cloud = Remote(Config.read(), identity or pipeline.index_path)
    return pipeline


class Remote:
    def __init__(self, config, path):
        self.config = config
        path = Path(path)
        try:
            identity = path.resolve().relative_to(Path(".rag").resolve()).as_posix()
        except ValueError:
            raise ValueError("Cloud indexes must live under the deployment .rag directory.") from None
        if identity == "." or path.resolve() != path.absolute():
            raise ValueError("Invalid cloud workspace location.")
        self.path = path
        self.binding = sha256(f"{config.url}|{config.namespace}|{identity}".encode()).hexdigest()

    def collection(self, size):
        if type(size) is not int or not 0 < size <= 65536:
            raise ValueError("Invalid vector dimension.")
        return f"{self.config.namespace}_passages_{size}"

    def token(self, generation):
        return sha256((self.binding + ":" + generation).encode()).hexdigest()

    def selector(self, generation, extra=None):
        must = [models.FieldCondition(key="scope", match=models.MatchValue(value=self.token(generation)))]
        if extra is not None:
            must.append(extra)
        return models.Filter(must=must)

    def count(self, client, active):
        return client.count(collection_name=self.collection(active["dimensions"]), exact=True,
                            count_filter=self.selector(active["generation"])).count

    def remove(self, active):
        if active.get("cloud") != self.binding:
            raise RuntimeError("Cloud workspace mismatch.")
        name = self.collection(active["dimensions"])
        with connection(self.config) as client:
            if client.collection_exists(name):
                client.delete(collection_name=name, points_selector=models.FilterSelector(
                    filter=self.selector(active["generation"])), wait=True)
                if self.count(client, active):
                    raise RuntimeError("Incomplete deletion.")

    def publish(self, folder, active, chunks, payloads):
        size = active["dimensions"]
        name = self.collection(size)
        generation = active["generation"]
        folder.mkdir()
        (folder / "remote.json").write_text(json.dumps(active), encoding="utf8")
        (folder / "passages.json").write_text(json.dumps(payloads, allow_nan=False), encoding="utf8")
        with connection(self.config) as client:
            if not client.collection_exists(name):
                try:
                    client.create_collection(collection_name=name, vectors_config=models.VectorParams(
                        size=size, distance=models.Distance.COSINE))
                except Exception:
                    if not client.collection_exists(name):
                        raise
            info = client.get_collection(name)
            vectors = info.config.params.vectors
            if vectors.size != size or vectors.distance != models.Distance.COSINE:
                raise ValueError("Collection configuration mismatch.")
            if "scope" not in info.payload_schema:
                client.create_payload_index(collection_name=name, field_name="scope",
                                            field_schema=models.PayloadSchemaType.KEYWORD, wait=True)
            for start in range(0, len(chunks), BATCH):
                check_time()
                points = []
                for i, chunk in enumerate(chunks[start:start+BATCH], start):
                    vector = chunk["vector"]
                    if len(vector) != size or not all(math.isfinite(v) for v in vector):
                        raise ValueError("Invalid vector.")
                    points.append(models.PointStruct(id=point_id(generation, i), vector=vector,
                        payload={"scope": self.token(generation)}))
                client.upsert(collection_name=name, points=points, wait=True)
            if self.count(client, active) != len(chunks):
                raise RuntimeError("Incomplete cloud upload.")


def point_id(generation, number):
    return str(uuid5(UUID(generation), str(number)))


class Reader:
    """Translate local row numbers to opaque IDs and constrain every remote operation."""
    def __init__(self, remote, folder, active, files=None):
        self.remote = remote
        self.active = active
        self.generation = active["generation"]
        self.collection = remote.collection(active["dimensions"])
        self.rows = json.loads((folder / "passages.json").read_text(encoding="utf8"))
        if len(self.rows) != active["count"]:
            raise RuntimeError("Cloud index metadata incomplete.")
        selected = set(files) if files is not None else None
        self.ids = {point_id(self.generation, i): i for i, row in enumerate(self.rows)
                    if selected is None or row["file"] in selected}
        self.numbers = list(self.ids.values())
        self.filtered = selected is not None

    def close(self):
        pass

    def _number(self, point):
        if point.payload.get("scope") != self.remote.token(self.generation):
            raise RuntimeError("Unexpected point scope.")
        return self.ids[str(point.id)]

    def query_points(self, *, query, limit, **kwargs):
        if not self.ids:
            return SimpleNamespace(points=[])
        with connection(self.remote.config) as client:
            extra = models.HasIdCondition(has_id=list(self.ids)) if self.filtered else None
            hits = client.query_points(collection_name=self.collection, query=query, limit=limit,
                                       query_filter=self.remote.selector(self.generation, extra),
                                       with_payload=True, with_vectors=False).points
            numbers = [self._number(p) for p in hits]
            return SimpleNamespace(points=[SimpleNamespace(id=i, payload=self.rows[i]) for i in numbers])

    def retrieve(self, *, ids, **kwargs):
        vectors = {}
        with connection(self.remote.config) as client:
            for start in range(0, len(ids), BATCH):
                check_time()
                wanted = [point_id(self.generation, i) for i in ids[start:start+BATCH]]
                selector = self.remote.selector(self.generation, models.HasIdCondition(has_id=wanted))
                points, _ = client.scroll(collection_name=self.collection, scroll_filter=selector,
                                          limit=len(wanted), with_payload=True, with_vectors=True)
                for point in points:
                    vectors[self._number(point)] = point.vector
            if set(vectors) != set(ids):
                raise RuntimeError("Missing cloud vectors.")
        return [SimpleNamespace(id=i, vector=vectors[i], payload=self.rows[i]) for i in ids]

    def scroll(self, *, offset, limit, with_vectors, **kwargs):
        start = offset or 0
        ids = self.numbers[start:start+limit]
        rows = self.retrieve(ids=ids) if with_vectors else [
            SimpleNamespace(id=i, payload=self.rows[i], vector=None) for i in ids]
        return rows, start+limit if start+limit < len(self.numbers) else None
