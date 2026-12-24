"""Private model smoke test on a public fixture. No workspace data is read."""
import os
import re
from pathlib import Path
from time import perf_counter

from rag_training.answer_modes import configure
from rag_training.pipeline import RAGPipeline
from rag_training.preferences import Preferences, resolve


def main():
    os.environ["PRIVACY_MODE"] = "private"
    lines = Path("docs/observatory.md").read_text(encoding="utf8").splitlines()
    row = dict(file="observatory.md", start=4, end=4, id="S1", text=lines[3])
    base = RAGPipeline(strategy="auto", deadline=180)
    question = "When are core hours?"
    for language, pattern in [("English", "[a-zA-Z]"), ("Hindi", "[\u0900-\u097f]"), ("Telugu", "[\u0c00-\u0c7f]")]:
        rag = configure(resolve(base, Preferences(language=language)), "balanced", question)
        start = perf_counter()
        answer = rag.answer_passages(question, [row])
        text = " ".join(c["text"] for c in answer)
        exact = bool(answer) and all(ref["quote"] in row["text"] for c in answer for ref in c["citations"])
        print(language, round(perf_counter()-start, 2), "seconds, requested script",
              bool(re.search(pattern, text)), "verified quotes", exact, flush=True)


if __name__ == "__main__":
    main()
