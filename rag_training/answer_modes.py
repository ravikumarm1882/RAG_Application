"""Request-local private answer profiles. Retrieval-only requests keep workspace defaults."""
import re
from copy import copy
from typing import Literal

from .grounding import search_topic, terms
from .providers import generation_input
from .runtime import event

AnswerMode = Literal["quick", "balanced", "deep"]
# Approximate budgets for serialized evidence including question and instructions.
# The Ollama model still controls its own token window and completion limit.
INPUT_BYTES = {"quick": 6000, "balanced": 12000, "deep": 18000}
COMPARISON = re.compile(r"\b(compare|comparison|comparing|versus|vs|differences?|contrast|both|across|conflicts?|contradictions?|disagree)\b", re.I)


def coverage_scores(question, texts):
    """Blend term coverage with original rank so semantic matches retain weight."""
    wanted = terms(search_topic(question))
    return [0.55 / (1 + i * 0.25) + 0.45 * len(wanted & terms(text)) / max(1, len(wanted))
            for i, text in enumerate(texts)]


def configure(pipeline, mode: AnswerMode, question, *, automatic_length=True):
    if pipeline.privacy != "private" or mode not in INPUT_BYTES:
        raise ValueError("Answer modes require Private AI and a supported profile.")
    local = copy(pipeline)
    local.answer_mode = mode
    multi = bool(COMPARISON.search(question) or question.count("?") > 1)
    rerank = mode == "deep" or (mode == "balanced" and multi)
    hint = ""
    if mode == "quick":
        local.top_k = min(3, pipeline.top_k)
        hint = "Give a brief answer with all necessary qualifications."
    elif mode == "deep":
        local.top_k = min(12, pipeline.top_k * 2)
        hint = "Give a detailed answer covering every requested aspect."
    if automatic_length and hint:
        local.instructions = "\n".join(filter(None, (pipeline.instructions, hint)))
    if rerank:
        local.reranker = pipeline.reranker or coverage_scores
        local.candidate_k = min(24, local.top_k * 2)
        if mode == "deep":
            local.mmr_lambda = 0.8
    elif mode == "quick":
        local.reranker = local.mmr_lambda = None
    event("answer_mode", profile=mode, depth=local.top_k, rerank=rerank)
    return local


def fit_evidence(prompt, passages, mode, *, question=None):
    """Retain whole passages and original citation IDs. Never split a linked path."""
    limit = INPUT_BYTES[mode]
    if mode == "quick" and question and not COMPARISON.search(question) and question.count("?") <= 1:
        wanted = terms(search_topic(question))
        # Narrow a simple lookup only when one passage covers every lexical anchor.
        if len(wanted) >= 2 and not any(p.get("_chain") for p in passages):
            matches = [p for p in passages if wanted <= terms(p["text"])]
            if len(matches) == 1 and matches[0] is passages[0]:
                passages = matches
    kept = []
    for passage in passages:
        size = len(generation_input(prompt, kept + [passage], question_last=True).encode())
        # Never discard the best match in favor of a shorter, lower-ranked passage.
        if not kept and size > INPUT_BYTES["deep"]:
            event("abstain", reason="context_limit")
            return []
        if not kept or size <= limit:
            kept.append(passage)
    if len(kept) != len(passages):
        event("context_trim", profile=mode, omitted=len(passages) - len(kept))
        if any(p.get("_chain") for p in passages):
            return []
    return kept
