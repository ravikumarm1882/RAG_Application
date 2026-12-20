"""Per-generation search accelerator for embedded collections."""
import math
import re
from collections import Counter, defaultdict
from heapq import nlargest

import numpy as np

from .runtime import check_time


class SearchIndex:
    def __init__(self, points, hnsw=False):
        self.points = points
        self.files = defaultdict(list)
        self.postings = defaultdict(list)
        self.lengths = []
        for i, point in enumerate(points):
            self.files[point.payload["file"]].append(i)
            counts = Counter(re.findall(r"\w+", point.payload["text"].casefold()))
            self.lengths.append(sum(counts.values()))
            for word, count in counts.items():
                self.postings[word].append((i, count))
        self.total = sum(self.lengths)
        self.matrix = np.asarray([p.vector for p in points], dtype="float32")
        self.rows = {p.id: i for i, p in enumerate(points)}
        for point in points:
            point.vector = None
        self.graph = None
        if hnsw and points:
            import faiss

            self.graph = faiss.IndexHNSWFlat(self.matrix.shape[1], 32, faiss.METRIC_INNER_PRODUCT)
            self.graph.hnsw.efConstruction = 128
            self.graph.hnsw.efSearch = 128
            self.graph.add(self.matrix)
        check_time()

    def scope(self, files):
        if files is None:
            return None
        return sorted({i for f in files for i in self.files.get(f, ())})

    def dense(self, vector, depth, scope):
        if not self.points or scope == []:
            return []
        query = np.asarray(vector, dtype="float32")
        if self.graph is not None and scope is None:
            _, ids = self.graph.search(query[None, :], min(depth, len(self.points)))
            return [self.points[i] for i in ids[0] if i >= 0]
        matrix = self.matrix if scope is None else self.matrix[scope]
        scores = matrix @ query
        ids = np.argsort(-scores, kind="stable")[:depth]
        return [self.points[i if scope is None else scope[i]] for i in ids]

    def lexical(self, question, depth, scope):
        allowed = None if scope is None else set(scope)
        count = len(self.points) if scope is None else len(scope)
        total = self.total if scope is None else sum(self.lengths[i] for i in scope)
        if not total:
            return []
        average = total / count
        scores = Counter()
        for word in dict.fromkeys(re.findall(r"\w+", question.casefold())):
            hits = self.postings.get(word, ())
            if allowed is not None:
                hits = [(i, n) for i, n in hits if i in allowed]
            weight = math.log((count + 1) / (len(hits) + 0.5))
            for i, n in hits:
                penalty = 1.5 * (0.25 + 0.75 * self.lengths[i] / average)
                scores[i] += weight * n * 2.5 / (n + penalty)
        return [self.points[i] for i in nlargest(depth, scores, key=lambda i: (scores[i], -i))]
