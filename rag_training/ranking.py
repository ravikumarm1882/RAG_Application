"""Optional local cross-encoder scoring and maximal marginal relevance."""

import logging
import math
from collections import OrderedDict
from hashlib import sha256
from threading import Lock

from .runtime import event


def cached_scores(scorer, capacity):
    """Cache deterministic scores without retaining questions or document text."""
    cache = OrderedDict()
    lock = Lock()

    def score(question, texts):
        key = tuple(sha256(text.encode()).digest() for text in (question, *texts))
        with lock:
            if key in cache:
                cache.move_to_end(key)
                event("cache_hit", cache="ranking")
                return cache[key]
        values = tuple(scorer(question, texts))
        if len(values) == len(texts) and all(0 <= s <= 1 for s in values):
            with lock:
                cache[key] = values
                if len(cache) > capacity:
                    cache.popitem(last=False)
        return values

    return score


class MiniLM:
    def __init__(self):
        self.model = None

    def __call__(self, question, texts):
        from flashrank import Ranker, RerankRequest

        if self.model is None:
            self.model = Ranker(model_name="ms-marco-MiniLM-L-12-v2", cache_dir=".rag/models")
        pairs = [{"id": i, "text": text} for i, text in enumerate(texts)]
        results = self.model.rerank(RerankRequest(query=question, passages=pairs))
        return [float(p["score"]) for p in sorted(results, key=lambda p: p["id"])]


def select_passages(question, candidates, limit, scorer, mmr_lambda, *, strict=False):
    """Return payloads without vectors. Scorers give one [0, 1] score per input."""
    if not candidates:
        return []
    relevance = [1 / i for i in range(1, len(candidates) + 1)]
    if scorer is not None and len(candidates) > 1:
        texts = [f"{p.get('section', '')}\n{p['text']}".strip() for p in candidates]
        try:
            scores = list(scorer(question, texts))
            if len(scores) != len(candidates) or not all(0 <= s <= 1 for s in scores):
                raise ValueError("Expected one score in [0, 1] per passage.")
            relevance = scores
        except Exception as exc:
            # Isolate optional model failures, but never report a fallback benchmark as reranked.
            message = f"Reranking failed ({type(exc).__name__}). Check the rerank extra and model cache."
            if strict:
                raise RuntimeError(message) from exc
            if not event("fallback", reason="reranker_failure", method="retrieval_order"):
                logging.getLogger(__name__).warning("%s Using retrieval ranks.", message)

    remaining = sorted(range(len(candidates)), key=relevance.__getitem__, reverse=True)
    if mmr_lambda is None:
        return [candidates[i] for i in remaining[:limit]]

    # Qdrant cosine collections return normalized vectors. Penalize only positive overlap.
    vectors = [p["vector"] for p in candidates]
    overlap = [0.] * len(candidates)
    selected = []
    while remaining and len(selected) < limit:
        best = max(remaining, key=lambda i: mmr_lambda * relevance[i]
                   - (1 - mmr_lambda) * overlap[i])
        selected.append({k: v for k, v in candidates[best].items() if k != "vector"})
        remaining.remove(best)
        for i in remaining:
            similarity = math.fsum(a * b for a, b in zip(vectors[i], vectors[best], strict=True))
            overlap[i] = max(overlap[i], similarity)
    return selected
