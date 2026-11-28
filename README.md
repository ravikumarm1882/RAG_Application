# RAG Training

A hands-on Python training project with a reusable package and CLI for asking questions across a folder of Markdown and plain-text documents. Gemini Embedding 2 powers cosine-similarity retrieval. Groq runs GPT-OSS 20B by default to draft claims with evidence.

## Run it

Use Python 3.10 or newer. From the project root, copy [`.env.example`](.env.example) to a local `.env` file:

```powershell
Copy-Item .env.example .env
```

Open `.env` and fill in `GEMINI_API_KEY` and `GROQ_API_KEY` with your own keys. Git ignores `.env`. You can also set the keys in your shell environment. The CLI accepts `GOOGLE_API_KEY` as a fallback for Gemini and `GROQ_MODEL` to select a Groq model that supports strict structured outputs.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
rag-training index docs
rag-training ask "When do public tours run?"
rag-training ask --json "What happens during a lightning alert?"
```

From the project root you can also run `python -m rag_training` with the same arguments. Replace `docs` with your document folder. Run `index` again after editing the documents. Each successful run replaces the active Qdrant database. The local database lives in `.rag/qdrant/` and stores source text, relative filenames, line ranges, and vectors. Hidden paths and symbolic links are skipped.

If you have a JSON index from the previous version, run `rag-training migrate-index` after installing the updated dependencies. It imports `.rag/index.json` into an empty Qdrant store without calling either API. You can also pass a different JSON file as an argument.

Each emitted claim has a citation ID and a verbatim quote from a retrieved passage. Citation line ranges identify the passage containing the quote. The CLI drops claims with missing or invalid citations and reports insufficient evidence when no claim survives. The quote check confirms provenance. Whether the quote supports the claim still depends on the model and can be reviewed against the displayed evidence.

Indexing sends document passages to Gemini. Asking sends the question to Gemini and sends the question and up to six retrieved passages, including filenames, to Groq. Qdrant runs in the Python process with no server or database account. Its embedded mode is intended for small local collections and supports one process accessing the store at a time.

## Use from Python

```python
from dotenv import load_dotenv
from rag_training import RAGPipeline

load_dotenv()
rag = RAGPipeline(index_path=".rag/qdrant", top_k=6)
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
