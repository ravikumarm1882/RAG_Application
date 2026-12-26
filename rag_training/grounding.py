"""Generation input budgeting and conservative checks on cited quantities."""

import json
import re
from decimal import Decimal

from .providers import CLAIMS_SCHEMA, OUTPUT_TOKENS, SYSTEM_PROMPT, generation_input


def fit_context(question, passages, window, count=None):
    """Keep whole ranked passages, preserving source IDs across skipped passages."""
    if count is None:
        try:
            import tiktoken
            encoding = tiktoken.get_encoding("o200k_base")
        except Exception as error:
            raise RuntimeError("Install the context extra and cache o200k_base.") from error

        def count(text):
            return len(encoding.encode_ordinary(text))

    # Allow for message framing and schema wrappers in addition to completion space.
    available = window - OUTPUT_TOKENS - 256 - count(SYSTEM_PROMPT) - count(json.dumps(CLAIMS_SCHEMA))
    if count(generation_input(question, [])) > available:
        raise ValueError("Context window too small for the question and reserved tokens.")
    selected = []
    for passage in passages:
        if count(generation_input(question, selected + [passage])) <= available:
            selected.append(passage)
    return selected


QUANTITY = re.compile(
    r"(?:(?P<currency>[$€£₹])\s*)?(?P<number>(?<!\d)-?\d+(?:,\d{3})*(?:\.\d+)?)"
    r"(?:[\s-]*(?P<unit>%|(?:days?|hours?|months?|years?|weeks?|gb|mb|usd|percent)\b))?",
    re.IGNORECASE,
)


def quantities(text):
    for match in QUANTITY.finditer(text):
        unit = (match["unit"] or "").lower().removesuffix("s")
        currency = match["currency"] or ""
        if unit == "usd":
            currency, unit = currency or "$", ""
        if unit == "percent":
            unit = "%"
        yield Decimal(match["number"].replace(",", "")), currency, unit


def quantities_supported(claim):
    evidence = {q for citation in claim["citations"] for q in quantities(citation["quote"])}
    for value, currency, unit in quantities(claim["text"]):
        if not any(value == n and (not currency or currency == c) and (not unit or unit == u)
                   for n, c, u in evidence):
            return False
    return True


# Lightweight lexical checks, independent of provider and evaluation labels.
COMMON = frozenset("""
a an the this that these those i my me we you our your their it its of for and or
in on by at over into from with to as is are was were be been do does did has have
how what when where which why who much many can could will would should please
tell give explain compare often about per under up after before next entirely
summarize summary key takeaways details across uploaded files specific find
""".split())
NEGATION = re.compile(r"\b(?:no|not|never|without|cannot)\b|n['’]t\b", re.I)


# Normalize common business vocabulary for question matching, never for numbers.
FORMS = {
    "approval": "approve", "working": "work", "worked": "work",
    "billing": "invoice", "bill": "invoice", "deadline": "due",
    "pricing": "price", "cost": "price", "vacation": "pto",
    "accrued": "accrue", "respond": "response", "included": "include",
    "monthly": "month", "yearly": "year",
}


def terms(text):
    words = re.findall(r"[^\W_]+", text.casefold())
    stems = (w.removesuffix("s") if len(w) > 4 and not w.endswith("ss") else w
             for w in words if w not in COMMON)
    result = {FORMS.get(w, w) for w in stems}
    if any(symbol in text for symbol in "$€£₹"):
        result.add("price")
    return result


def search_topic(question):
    """Strip request framing only when a searchable subject remains."""
    topic = re.sub(r"^(?:please\s+)?(?:ge|give|get|show|tell)\s+me\s+", "", question.strip(), flags=re.I)
    topic = re.sub(r"\s+(?:from|in)\s+(?:the|this|my|these)\s+(?:uploaded\s+)?"
                   r"(?:documents?|files?|pdfs?)\s*([?.!]*)$", r"\1", topic, flags=re.I)
    return topic if terms(topic) else question


def transposed(word, available):
    if not 5 <= len(word) <= 40 or not word.isalpha():
        return False
    return any(word[:i] + word[i:i+2][::-1] + word[i+2:] in available
               for i in range(len(word) - 1))


def relevant(question, evidence, *, query=True):
    """Require concrete anchors, allowing minor typos and common paraphrases."""
    if query:
        question = search_topic(question)
    subject = question.partition("?")[0]
    requested = terms(subject)
    available = terms(evidence)
    # A general policy does not establish eligibility for a named group.
    if query:
        qualifier = re.search(r"\bfor\s+(.+)$", subject, re.I)
        if qualifier:
            scope = terms(qualifier[1]) - terms(subject[:qualifier.start()])
            if scope and not scope & available and not any(transposed(w, available) for w in scope):
                return False
    hits = len(requested & available)
    minimum = 2 if query and len(requested) == 2 else (len(requested) + 1) // 2
    if hits and hits < minimum:
        hits += sum(transposed(w, available) for w in requested - available)
    return hits >= minimum


def intact_quote(quote, passage):
    """Reject fragments cut from larger words or numbers and omitted nearby negations."""
    for match in re.finditer(re.escape(quote), passage):
        left, right = passage[:match.start()], passage[match.end():]
        if left and left[-1].isalnum() and quote[0].isalnum():
            continue
        if right and right[0].isalnum() and quote[-1].isalnum():
            continue
        if quote[0].isdigit() and re.search(r"(?:\d[.,]|[$€£₹-])$", left):
            continue
        if quote[-1].isdigit() and re.match(r"[.,]\d|%", right):
            continue
        if re.search(r"(?:\bnot|\bnever|\bno|\bcannot|n['’]t)\s+$", left, re.I):
            continue
        return True
    return False


def conflicting_amounts(citations, passages):
    """Detect otherwise identical lines giving incompatible numeric amounts."""
    patterns = {}
    for passage in passages:
        for line in passage["text"].splitlines():
            amounts = tuple(quantities(line))
            if amounts:
                key = QUANTITY.sub("#", line).strip().casefold()
                patterns.setdefault(key, set()).add(amounts)
    for ref in citations:
        for line in ref["quote"].splitlines():
            key = QUANTITY.sub("#", line).strip().casefold()
            if len(patterns.get(key, ())) > 1:
                return True
    return False


def grounded_claim(claim):
    quotes = " ".join(c["quote"] for c in claim["citations"])
    text = claim["text"]
    if not quantities_supported(claim) or not relevant(text, quotes, query=False):
        return False
    if bool(NEGATION.search(text)) != bool(NEGATION.search(quotes)):
        return False
    return True


def confidence(claims):
    """Describe textual support only. Never estimate probability of truth."""
    def direct(claim):
        text = claim["text"].strip().casefold().rstrip(".")
        return text and any(text == ref["quote"].casefold().rstrip(".")
                            for ref in claim["citations"])

    return "direct" if claims and all(map(direct, claims)) else "partial"
