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
    r"(?:(?P<currency>[$€£])\s*)?(?P<number>(?<!\d)-?\d+(?:,\d{3})*(?:\.\d+)?)"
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
