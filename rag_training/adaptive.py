"""Bounded second pass over already scoped hybrid results."""
import re

from .graph import visible_text
from .grounding import terms
from .runtime import event

# Match a whole identifier, never the prefix of another part number.
LITERAL = re.compile(r'["“]([^"”\n]{2,100})["”]|(?<![\w/-])(\w+(?:[-_/]\w+)+)(?![\w/-])')


def candidate_depth(limit):
    return max(limit, min(24, max(8, limit * 2)))


def prioritize(question, candidates, limit):
    """Keep retrieval order unless a stronger match is available."""
    if len(candidates) < 2:
        return candidates
    wanted = terms(question)
    literals = [re.compile(r"(?<![\w/-])" + re.escape(a or b) + r"(?![\w/-])", re.I)
                for a, b in LITERAL.findall(question)[:6]]
    if not literals and len(wanted) < 2:
        return candidates

    def match(passage):
        text = visible_text((passage.get("section") or "") + "\n" + passage["text"])
        return sum(bool(expr.search(text)) for expr in literals), len(wanted & terms(text))

    first = match(candidates[0])
    if first == (len(literals), len(wanted)):
        return candidates

    matches = [first] + [match(row) for row in candidates[1:]]
    best = max(matches)
    # A stray word deep in the candidate pool must not displace a semantic hit.
    if best <= first or (not best[0] and best[1] < max(2, (len(wanted) + 1) // 2)):
        return candidates

    def score(i):
        exact, overlap = matches[i]
        return (exact, .6 * overlap / max(1, len(wanted)) + .4 / (1 + i * .25))

    order = sorted(range(len(candidates)), key=score, reverse=True)
    # Bound downstream scoring while retaining headroom for diversity selection.
    pool = [candidates[i] for i in order[:limit + 4]]
    event("adaptive_rank", examined=len(candidates), shortlisted=len(pool))
    return pool
