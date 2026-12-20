"""Compare warmed single-query search on synthetic normalized vectors."""
import argparse
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

import faiss
import numpy as np

from rag_training.search_index import SearchIndex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-recall", type=float, default=0.0)
    args = parser.parse_args()
    faiss.omp_set_num_threads(2)
    rng = np.random.default_rng(42)
    vectors = rng.standard_normal((5100, 384), dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    points = [SimpleNamespace(id=i, vector=v, payload={"file": str(i % 5), "text": ""})
              for i, v in enumerate(vectors[:5000])]
    start = perf_counter()
    index = SearchIndex(points, True)
    print("build_s", round(perf_counter() - start, 3))
    graph = index.graph
    results = []
    for backend in (None, graph):
        index.graph = backend
        index.dense(vectors[-1], 10, None)
        start = perf_counter()
        results.append([{p.id for p in index.dense(q, 10, None)} for q in vectors[-100:]])
        print("hnsw_ms" if backend else "exact_ms", (perf_counter()-start)*10)
    recall = mean(len(a & b)/10 for a, b in zip(*results))
    print("recall@10", recall)
    if recall < args.min_recall:
        raise SystemExit(f"Recall below {args.min_recall}")


if __name__ == "__main__":
    main()
