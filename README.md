# RAG Training

A hands-on Python training project with a reusable package and CLI for asking questions across a folder of Markdown and plain-text documents. Gemini Embedding 2 powers cosine-similarity retrieval. Groq runs GPT-OSS 20B by default to draft claims with evidence.

## Run it

Use Python 3.10 or newer. Set `GEMINI_API_KEY` and `GROQ_API_KEY` in your environment or your local `.env` file. The CLI also accepts `GOOGLE_API_KEY` as a fallback for Gemini and `GROQ_MODEL` to override the chat model with one that supports strict structured outputs.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
rag-training index docs
rag-training ask "When do public tours run?"
rag-training ask --json "What happens during a lightning alert?"
```

From the project root you can also run `python rag.py` or `python -m rag_training` with the same arguments. Replace `docs` with your document folder. Run `index` again after editing the documents. Each successful indexing run replaces `.rag/index.json`. The index contains source text, relative filenames, line ranges, and vectors. Hidden paths and symbolic links are skipped.

Each emitted claim has a citation ID and a verbatim quote from a retrieved passage. Citation line ranges identify the passage containing the quote. The CLI drops claims with missing or invalid citations and reports insufficient evidence when no claim survives. The quote check confirms provenance. Whether the quote supports the claim still depends on the model and can be reviewed against the displayed evidence.

Indexing sends document passages to Gemini. Asking sends the question to Gemini and sends the question and up to six retrieved passages, including filenames, to Groq. The local index uses a linear similarity scan and is intended for small document collections.

## Use from Python

```python
from dotenv import load_dotenv
from rag_training import RAGPipeline

load_dotenv()
rag = RAGPipeline(index_path=".rag/index.json", top_k=6)
rag.index("docs")  # Run once per document update.
claims = rag.ask("When do public tours run?")
for claim in claims:
    print(claim["text"], claim["citations"])
```

`rag.retrieve(question)` returns passages with IDs and source locations without calling Groq. `rag.ask(question)` returns validated claims and their citations, or an empty list when none pass validation. The CLI loads `.env` automatically. Applications importing the package can set environment variables or load their own `.env` file.

To integrate another provider or test offline, pass an `embedder(text)` callable that returns a numeric vector and a unique `embedding_model` identifier. The embedder receives the formatted document or query text. Use a separate `index_path` per corpus or embedding model. Pass a `generator(question, passages)` callable to customize answer generation. It must return a dictionary with a `claims` list, each claim containing `text` and an `evidence` list of `{"id": "S1", "quote": "..."}` objects.

## Provider references

- [Gemini embeddings](https://ai.google.dev/gemini-api/docs/embeddings)
- [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs)
