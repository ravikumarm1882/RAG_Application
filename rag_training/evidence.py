"""Conservative source-line answers for explicit comparisons and reporting deadlines."""
import re

from .grounding import NEGATION, terms
from .graph import visible_text

PAIR = re.compile(r"^compare (.+?) (?:of|on|for|between) (.+?) (?:and|vs\.?|versus) (.+)$", re.I)
REVERSE = re.compile(r"^compare (.+?) (?:and|vs\.?|versus) (.+?) (?:by|on|for) (.+)$", re.I)
PRICE = re.compile(r"[$€£₹]\s*\d[\d,.]*\s*(?:/|per\s+)(?:month|mo)\b", re.I)
RESPONSE = re.compile(r"\b\d+(?:\.\d+)?[- ](?:business )?(?:hours?|minutes?|days?)\s+response\b"
                      r"|\bresponse(?: time| target)?(?: is| of| within|:)?\s+\d+\s+(?:hours?|minutes?|days?)\b", re.I)
DEADLINE = re.compile(r"\breport(?:ed|ing)?\b.*?\bwithin\s+\d+\s+(?:hours?|days?|minutes?)\b", re.I)


def direct_evidence(question, passages):
    """Return None for ordinary generation, [] for ambiguous or incomplete evidence."""
    query = " ".join(question.rstrip("?. ").split())
    pair = PAIR.fullmatch(query)
    reverse = REVERSE.fullmatch(query)
    lines = [(p["id"], line.strip()) for p in passages for line in p["text"].splitlines()
             if line.strip() and line.strip() in visible_text(p["text"])]
    if pair or reverse:
        if pair:
            attr, first, second = pair.groups()
        else:
            first, second, attr = reverse.groups()
        attributes = re.split(r"\s+and\s+|,\s*", attr.lower())
        checks = []
        for name in attributes:
            if re.fullmatch(r"(?:monthly )?(?:prices?|costs?|pricing|fees?)", name):
                checks.append(PRICE)
            elif re.fullmatch(r"(?:support )?response (?:time|target|sla)s?", name):
                checks.append(RESPONSE)
            else:
                return None
        subjects = [re.compile(r"(?<!\w)" + re.escape(s) + r"(?!\w)", re.I) for s in (first, second)]
        found = []
        for i, subject in enumerate(subjects):
            for check in checks:
                matches = {}
                for source, line in lines:
                    anchor = subject.search(line)
                    if not anchor or not check.search(line):
                        continue
                    values = list(check.finditer(line))
                    if (subjects[1-i].search(line) or len(values) != 1 or NEGATION.search(line)
                            or anchor.start() > 0 and line[:anchor.start()].strip("-* \t").lower() not in ("", "the")
                            or values[0].start() < anchor.end()):
                        return []
                    matches.setdefault(line, source)
                if len(matches) != 1:
                    return []
                line, source = next(iter(matches.items()))
                if (source, line) not in found:
                    found.append((source, line))
        return found
    if query.lower().startswith("when ") and "reported" in terms(query):
        anchors = terms(query)
        matches = {line: source for source, line in lines if anchors <= terms(line) and DEADLINE.search(line)}
        if matches:
            if len(matches) != 1 or NEGATION.search(next(iter(matches))):
                return []
            line, source = next(iter(matches.items()))
            return [(source, line)]
    return None
