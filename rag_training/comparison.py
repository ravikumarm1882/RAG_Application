"""Compare bounded, verbatim fields without giving uploaded text to a model."""
from collections import defaultdict
import re
from time import perf_counter
from decimal import Decimal

from .runtime import check_time

FIELD = re.compile(r"^(.{1,96}?)\s*(?:[:|=]|\s+[–—-]\s+|\s+(?:is|are|requires?|provides?|includes?)\s+)\s*(.+)$", re.I)
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)")
POLARITY = re.compile(r"\b(?:not\s+(?:allowed|covered|included|permitted|eligible|required)|"
                      r"allowed|covered|included|permitted|eligible|required|excluded|prohibited|"
                      r"forbidden|yes|no|optional|mandatory)\b", re.I)
NEGATIVE = {"excluded", "prohibited", "forbidden", "no", "optional"}
MAX_ROWS = 60


def clean(value):
    return " ".join(value.casefold().split()).rstrip(". ")


def extract(line):
    text = line.strip(" \t*|#•").removeprefix("- ")
    match = FIELD.fullmatch(text)
    if match:
        label, value = match.groups()
        # Keep the predicate when it changes the meaning of a field.
        verb = text[match.end(1):match.start(2)].strip().lower()
        if verb.startswith(("require", "provide", "include")):
            label += " " + verb
        return label.strip(" *"), value.strip(" *")
    # Preserve the scope of prose clauses rather than combining unrelated numbers.
    if NUMBER.search(text):
        return NUMBER.sub("#", text), text
    return None


def signature(value):
    value = clean(value)
    polarity = POLARITY.search(value)
    if polarity:
        word = polarity[0]
        group = {"allowed": "permission", "permitted": "permission", "forbidden": "permission",
                 "prohibited": "permission", "included": "coverage", "covered": "coverage",
                 "excluded": "coverage", "mandatory": "requirement", "optional": "requirement",
                 "required": "requirement", "eligible": "eligibility"}.get(word.split()[-1], "boolean")
        return (group, value[:polarity.start()] + "?" + value[polarity.end():],
                word.startswith("not ") or word in NEGATIVE)
    if NUMBER.search(value):
        def normalize(n):
            if n.count(".") <= 1 and "," not in n:
                return Decimal(n)
            return n
        return ("number", NUMBER.sub("#", value), tuple(map(normalize, NUMBER.findall(value))))
    return None


def classify(cells, versions):
    present = [cell for cell in cells if cell]
    if versions and len(present) == 1:
        return "Added" if cells[1] else "Removed"
    if len(present) < 2:
        return "Single source"
    values = [set(clean(ref["value"]) for ref in cell) for cell in present]
    if all(v == values[0] for v in values):
        return "Same"
    if versions:
        return "Modified"
    if all(len(v) == 1 for v in values):
        signatures = [signature(next(iter(v))) for v in values]
        if all(signatures) and len({s[:2] for s in signatures}) == 1 and len(set(signatures)) > 1:
            return "Possible conflict"
    return "Different"


def compare(groups, *, versions=False, conflicts=False, topic=""):
    started = perf_counter()
    fields, labels = defaultdict(lambda: [[] for _ in groups]), {}
    partial = False
    for column, parts in enumerate(groups.values()):
        seen = set()
        scanned = 0
        for p in parts:
            check_time()
            for offset, source in enumerate(p["text"].split("\n")):
                quote = source.strip()
                scanned += len(source) + 1
                if scanned > 250_000:
                    partial = True
                    break
                if not quote or quote in seen:
                    continue
                seen.add(quote)
                if len(quote) > 600:
                    partial = True
                    continue
                pair = extract(quote)
                if not pair:
                    if not versions:
                        continue
                    pair = (quote, quote)
                label, value = pair
                key = clean(label)
                if not key or not value:
                    continue
                if len(fields) >= 1500 and key not in fields:
                    partial = True
                    continue
                labels.setdefault(key, label)
                refs = fields[key][column]
                if len(refs) >= 3:
                    partial = True
                    continue
                line = min(p["start"] + offset, p["end"])
                refs.append(dict(file=p["file"], value=value, quote=quote, start=line, end=line,
                                 page=p.get("page"), source_hash=p.get("source_hash")))
            if scanned > 250_000:
                break

    rows = []
    for key, cells in fields.items():
        status = classify(cells, versions)
        if conflicts and status != "Possible conflict":
            continue
        if versions and status == "Same":
            continue
        if topic and clean(topic) not in key and not any(
                clean(topic) in clean(r["quote"]) for cell in cells for r in cell):
            continue
        rows.append(dict(topic=labels[key], status=status, cells=cells))
    priority = {"Possible conflict": 0, "Modified": 0, "Different": 1, "Same": 2}
    rows.sort(key=lambda row: priority.get(row["status"], 3))
    return dict(columns=list(groups), rows=rows[:MAX_ROWS], partial=partial or len(rows) > MAX_ROWS,
                elapsed_ms=round((perf_counter() - started)*1000, 2))
