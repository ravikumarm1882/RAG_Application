import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

from .providers import EMBEDDING_MODEL, gemini_embed, groq_generate


INDEX_VERSION = 1
INDEX_PATH = Path(".rag/index.json")
CHUNK_SIZE = 1400


def chunk_document(text, file):
    lines = text.split("\n")
    start = 1
    buffer = ""
    for number, line in enumerate(lines, 1):
        if buffer and len(buffer) + len(line) > CHUNK_SIZE:
            if buffer.strip():
                yield dict(file=file, start=start, end=number - 1, text=buffer.strip())
            buffer = ""
            start = number
        while len(line) > CHUNK_SIZE:
            segment, line = line[:CHUNK_SIZE], line[CHUNK_SIZE:]
            if segment.strip():
                yield dict(file=file, start=number, end=number, text=segment.strip())
        buffer += line + "\n"
    if buffer.strip():
        yield dict(file=file, start=start, end=len(lines), text=buffer.strip())


def documents(directory):
    for path in sorted(directory.iterdir()):
        if path.name.startswith(".") or path.name == "node_modules" or path.is_symlink():
            continue
        if path.is_dir():
            yield from documents(path)
        elif path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            yield path


def validate_claims(output, passages):
    sources = {passage["id"]: passage for passage in passages}
    claims = output.get("claims") if isinstance(output, dict) else None
    if not isinstance(claims, list):
        return []
    validated = []
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        text, evidence = claim.get("text"), claim.get("evidence")
        if not isinstance(text, str) or not text.strip() or not isinstance(evidence, list) or not evidence:
            continue
        citations = []
        for item in evidence:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                break
            passage = sources.get(item["id"])
            quote = item.get("quote")
            if not passage or not isinstance(quote, str) or not quote.strip() or quote.strip() not in passage["text"]:
                break
            citations.append({
                **{key: passage[key] for key in ("id", "file", "start", "end")},
                "quote": quote.strip(),
            })
        else:
            validated.append({"text": text.strip(), "citations": citations})
    return validated


class RAGPipeline:
    """Index local documents, retrieve evidence, and return validated claims."""

    def __init__(
        self, index_path=INDEX_PATH, *, top_k=6, embedder=gemini_embed,
        generator=groq_generate, embedding_model=None,
    ):
        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        if embedder is not gemini_embed and (
            not embedding_model or embedding_model == EMBEDDING_MODEL
        ):
            raise ValueError("Set a distinct embedding_model identifier for a custom embedder.")
        self.index_path = Path(index_path)
        self.top_k = top_k
        self.embedder = embedder
        self.generator = generator
        self.embedding_model = embedding_model or EMBEDDING_MODEL

    def _embed(self, text):
        vector = list(self.embedder(text))
        if not vector or not all(math.isfinite(value) for value in vector):
            raise ValueError("The embedder returned an empty or non-finite vector.")
        norm = math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            raise ValueError("The embedder returned a vector with invalid length.")
        return [value / norm for value in vector]

    def index(self, directory):
        """Build or replace the index and return the number of passages."""
        directory = Path(directory)
        index_path = self.index_path
        chunks = []
        for path in documents(directory):
            file = path.relative_to(directory).as_posix()
            chunks.extend(chunk_document(path.read_text(encoding="utf-8-sig"), file))
        if not chunks:
            raise RuntimeError("No readable text found in Markdown or TXT files.")
        for chunk in chunks:
            chunk["vector"] = self._embed(f'title: {chunk["file"]} | text: {chunk["text"]}')
        if len({len(chunk["vector"]) for chunk in chunks}) != 1:
            raise ValueError("The embedder returned vectors of different dimensions.")
        index_path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=index_path.parent, delete=False) as output:
            temp_path = Path(output.name)
            try:
                json.dump({"version": INDEX_VERSION, "model": self.embedding_model, "chunks": chunks}, output)
                output.close()
                temp_path.replace(index_path)
            finally:
                output.close()
                temp_path.unlink(missing_ok=True)
        return len(chunks)

    def retrieve(self, question):
        """Return the top passages and their query-local citation IDs."""
        question = question.strip()
        if not question:
            raise ValueError("Supply a non-empty question.")
        index_path = self.index_path
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise RuntimeError("Index missing. Run the index command first.") from error
        except json.JSONDecodeError as error:
            raise RuntimeError("Could not read the index. Rebuild it with the index command.") from error
        if index.get("version") != INDEX_VERSION or index.get("model") != self.embedding_model:
            raise RuntimeError("Index format or embedding model changed. Rebuild the index.")
        query = self._embed(f"task: question answering | query: {question}")
        chunks = index["chunks"]
        if any(len(chunk["vector"]) != len(query) for chunk in chunks):
            raise RuntimeError("Embedding dimensions changed. Rebuild the index.")
        ranked = sorted(chunks, key=lambda chunk: math.fsum(
            left * right for left, right in zip(query, chunk["vector"], strict=True)
        ), reverse=True)
        return [
            {**{key: chunk[key] for key in ("file", "start", "end", "text")}, "id": f"S{number}"}
            for number, chunk in enumerate(ranked[:self.top_k], 1)
        ]

    def ask(self, question):
        """Generate claims and keep only those with verifiable quotes."""
        question = question.strip()
        passages = self.retrieve(question)
        output = self.generator(question, [passage.copy() for passage in passages])
        return validate_claims(output, passages)
