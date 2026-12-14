"""Directed passage links and a bounded, read-only retrieval agent."""

import posixpath
import re
from collections import defaultdict, deque
from pathlib import PurePosixPath
from urllib.parse import unquote

from .grounding import terms
from .runtime import check_time, event, stage


LINK = re.compile(r"\[\[([^\]\n|]+)(?:\|[^\]\n]*)?\]\]|\[[^\]\n]*\]\(([^)\n]+)\)")


def visible_text(text):
    """Keep link labels in relevance checks without exposing destinations as evidence."""
    def label(match):
        raw = match.group()
        if match[1]:
            return raw[2:-2].split("|")[-1]
        return raw[1:raw.index("](")]
    return LINK.sub(label, text)


def identity(passage):
    return passage.get("chunk_id") or (
        passage["file"], passage["start"], passage["end"], passage["text"]
    )


def numbered(passages):
    return [dict(p, id=f"S{i}") for i, p in enumerate(passages, 1)]


def slug(name):
    return re.sub(r"[^\w]+", "-", name.casefold()).strip("-")


def named_seed(question, seeds):
    """Only follow a single named document. Preserve ordinary comparison rankings."""
    query = "-" + slug(question) + "-"
    matches = [p for p in seeds if "-" + slug(PurePosixPath(p["file"]).stem) + "-" in query]
    if len(matches) == 1 and LINK.search(matches[0]["text"]):
        return matches[0]
    return None


class PassageGraph:
    def __init__(self, passages):
        self.files = defaultdict(list)
        self.sections = defaultdict(dict)
        self.entities = defaultdict(dict)
        for p in passages:
            check_time()
            self.files[p["file"]].append(p)
            section = p.get("section", "").split(" > ")[-1]
            stem = slug(PurePosixPath(p["file"]).stem)
            if stem:
                self.entities[stem].setdefault(p["file"], p)
            if slug(section):
                parent = p.get("parent_id") or identity(p)
                self.sections[slug(section)].setdefault(parent, p)

    def neighbors(self, source):
        """Resolve indexed targets only. Skip ambiguous names and external URLs."""
        for _, target in self._edges(source):
            yield target

    def _edges(self, source):
        for link in LINK.finditer(source["text"]):
            if link[1]:
                name = slug(link[1])
                matches = self.sections.get(name) or self.entities.get(name, {})
                if len(matches) == 1:
                    yield link.group(), next(iter(matches.values()))
                continue
            path, _, anchor = unquote(link[2].strip()).partition("#")
            if ":" in path or path.startswith("/") or "\\" in path:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(source["file"]), path))
            candidates = self.files.get(target if path else source["file"], ())
            if anchor:
                candidates = [p for p in candidates if p.get("child_index", 0) == 0
                              and slug(p.get("section", "").split(" > ")[-1]) == slug(anchor)]
                if len(candidates) != 1:
                    continue
            if candidates:
                yield link.group(), candidates[0]

    def chain(self, question, root, limit):
        """Return a unique path only if a linked passage adds requested evidence."""
        missing = terms(question) - terms(visible_text(root["text"]))
        path = [root]
        for _ in range(min(2, limit - 1)):
            if not missing:
                break
            check_time()
            edges = {(link, identity(p)): p for link, p in self._edges(path[-1])}
            if len(edges) != 1:
                break
            (link, key), target = next(iter(edges.items()))
            if any(identity(p) == key for p in path):
                break
            # A citation from the right document must also establish the link.
            path[-1] = dict(path[-1], _bridge=link)
            path.append(target)
            if missing & terms(visible_text(target["text"])):
                return numbered(dict(p, _chain=True) for p in path)
        return []

    def expand(self, seeds, limit):
        """Visit the best hit and its two-hop neighborhood, then fill from retrieval."""
        if not seeds:
            return []
        queue = deque([(seeds[0], 0)])
        found = {}
        while queue and len(found) < limit:
            check_time()
            node, hops = queue.popleft()
            if identity(node) in found:
                continue
            found[identity(node)] = node
            if hops < 2:
                queue.extend((p, hops + 1) for p in self.neighbors(node))
        event("graph", visited=len(found))
        for seed in seeds:
            found.setdefault(identity(seed), seed)
        return numbered(list(found.values())[:limit])


def run_agent(question, seeds, graph, lookup, planner, limit):
    """Two tool calls at most, followed by a mandatory terminal decision."""
    pool = {identity(p): p for p in seeds}
    used = set()
    for step in range(3):
        passages = numbered(pool.values())
        sources = {p["id"]: p for p in passages}
        with stage("agent_plan"):
            action = planner(question, passages, step == 2)
        if not isinstance(action, dict):
            raise RuntimeError("Invalid agent action.")
        tool, ids, query = (action.get(k) for k in ("tool", "ids", "query"))
        if (tool not in ("finish", "abstain", "lookup", "follow")
                or not isinstance(ids, list) or not isinstance(query, str)
                or any(not isinstance(i, str) or i not in sources for i in ids)
                or len(set(ids)) != len(ids)):
            raise RuntimeError("Invalid agent action.")
        event("agent", step=step + 1, tool=tool, candidates=len(pool))
        if tool == "abstain":
            return []
        if tool == "finish":
            if not ids or len(ids) > limit:
                return []
            return numbered(sources[i] for i in ids)
        if step == 2:
            return []
        query = " ".join(query.split())
        if tool == "follow" and len(ids) == 1 and not query:
            key = ("follow", ids[0])
        elif tool == "lookup" and not ids and 0 < len(query) <= 256:
            key = ("lookup", query.casefold())
        else:
            raise RuntimeError("Invalid agent tool arguments.")
        if key in used:
            return []
        used.add(key)
        check_time()
        results = graph.neighbors(sources[ids[0]]) if tool == "follow" else lookup(query)
        before = len(pool)
        for p in results:
            pool.setdefault(identity(p), p)
            if len(pool) - before >= limit:
                break
        if len(pool) == before:
            return []
    return []
