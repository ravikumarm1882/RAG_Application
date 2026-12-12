"""One bounded correction round, with all reviews grounded in the original question."""

from .runtime import event, stage


def _queries(question, plan):
    if not isinstance(plan, list) or not all(isinstance(q, str) for q in plan):
        raise RuntimeError("Invalid corrective search plan.")
    seen = {" ".join(question.split()).casefold()}
    for query in plan:
        query = " ".join(query.split())
        if not query or len(query) > 512 or query.casefold() in seen:
            continue
        seen.add(query.casefold())
        yield query
        if len(seen) == 3:
            break


def _review(question, passages, assess):
    if not passages:
        return "insufficient", []
    with stage("evidence_review"):
        result = assess(question, passages)
    if not isinstance(result, dict):
        raise RuntimeError("Invalid evidence review.")
    status, ids = result.get("status"), result.get("ids")
    sources = {p["id"]: p for p in passages}
    if (status not in ("sufficient", "partial", "insufficient", "conflicting")
            or not isinstance(ids, list)
            or any(not isinstance(i, str) or i not in sources for i in ids)
            or len(set(ids)) != len(ids) or (status == "sufficient" and not ids)):
        raise RuntimeError("Invalid evidence review.")
    return status, [sources[i] for i in ids]


def correct(question, search, assess, rewrite, limit):
    pool = {}

    def add(query):
        for p in search(query):
            key = p.get("chunk_id") or (p["file"], p["start"], p["end"], p["text"])
            if key not in pool:
                pool[key] = dict(p, id=f"S{len(pool) + 1}")

    add(question)
    for round_number in (1, 2):
        status, selected = _review(question, list(pool.values()), assess)
        event("evidence", round=round_number, status=status, candidates=len(pool))
        if status == "sufficient":
            if len(selected) > limit:
                event("abstain", reason="passage_limit")
                return []
            return [dict(p, id=f"S{i}") for i, p in enumerate(selected, 1)]
        if status == "conflicting" or round_number == 2:
            break
        with stage("rewrite"):
            queries = list(_queries(question, rewrite(question)))
        before = len(pool)
        for query in queries:
            add(query)
        event("correction", searches=len(queries), added=len(pool) - before)
        if len(pool) == before:
            break
    event("abstain", reason=status)
    return []
