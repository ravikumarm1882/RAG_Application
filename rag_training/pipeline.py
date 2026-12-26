import json
import math
from hashlib import sha256
from pathlib import Path

from .document_crypto import binary, text_stream
from .answer_modes import COMPARISON, fit_evidence
from .evidence import direct_evidence
from .media import fingerprint, recognize, image_text
from .formats import IMAGES, office_text, check_office
from .local_ai import LocalEmbedder, privacy_mode
from .chunking import CHUNK_SIZE, chunk_document
from .corrective import correct
from .adaptive import candidate_depth, prioritize
from .grounding import (claim_issue, conflicting_amounts, conflicting_rules, fit_context, intact_quote,
                        quantities_supported, relevant, search_topic, terms)
from .graph import PassageGraph, run_agent, named_seed, visible_text
from .providers import (
    EMBEDDING_MODEL, gemini_embed, groq_assess, groq_generate, groq_plan, groq_rewrite, groq_verify,
)
from .ranking import MiniLM, cached_scores, select_passages
from .runtime import Runtime, check_time, event, operation, stage
from .store import QdrantStore


LEGACY_INDEX_PATH = Path(".rag/index.json")
INDEX_PATH = Path(".rag/qdrant")


def document_input(chunk):
    title = chunk["file"]
    if chunk.get("section"):
        title += " > " + chunk["section"]
    return f'title: {title} | text: {chunk["text"]}'


FORMATS = {".md", ".txt", ".csv", ".pdf", ".docx", ".xlsx", ".pptx"} | IMAGES


def read_document(path, *, page_starts=None, suffix=None):
    suffix = suffix or path.suffix.lower()
    if suffix in {".md", ".txt", ".csv"}:
        with text_stream(path) as source:
            return source.read()
    try:
        if suffix in IMAGES:
            text = image_text(path) or "[Image without readable text]"
        elif suffix in {".xlsx", ".pptx"}:
            text = office_text(path, suffix)
        elif suffix == ".pdf":
            from pypdf import PdfReader
            with binary(path) as source:
                pages = []
                line = 1
                for page in PdfReader(source).pages:
                    if page_starts is not None:
                        page_starts.append(line)
                    body = page.extract_text().replace("\r\n", "\n")
                    if not body.strip():
                        body = recognize(path, len(pages))
                    pages.append(body)
                    line += body.count("\n") + 1
                text = "\n".join(pages)
        else:
            from docx import Document
            from docx.table import Table
            check_office(path)
            lines = []
            with binary(path) as source:
                document = Document(source)
            for block in document.iter_inner_content():
                if isinstance(block, Table):
                    lines.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
                else:
                    lines.append(block.text)
            text = "\n".join(lines)
    except Exception as exc:
        raise ValueError(f"Cannot extract text from {path.name}.") from exc
    if not text.strip():
        raise ValueError(f"No readable text in {path.name}.")
    return text


def documents(directory):
    for path in sorted(directory.iterdir()):
        if path.name.startswith(".") or path.name == "node_modules" or path.is_symlink() or path.resolve().parent != directory.resolve():
            continue
        if path.is_dir():
            yield from documents(path)
        elif path.is_file() and path.suffix.lower() in FORMATS:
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
            quote = quote.strip()
            if any(c["id"] == item["id"] and c["quote"] == quote for c in citations):
                continue
            # Repeated excerpts have ambiguous line numbers. Keep passage bounds then.
            position = passage["text"].index(quote)
            location = {}
            if passage["text"].find(quote, position + 1) == -1:
                first = passage["start"] + passage["text"][:position].count("\n")
                last = first + quote.count("\n")
                if (first, last) != (passage["start"], passage["end"]) and last <= passage["end"]:
                    location = {"quote_start": first, "quote_end": last}
            citations.append({
                **location,
                **{key: passage[key] for key in ("id", "file", "start", "end")},
                **{k: passage[k] for k in ("page", "source_hash") if k in passage},
                "quote": quote.strip(),
            })
        else:
            validated.append({"text": text.strip(), "citations": citations})
    return validated


class RAGPipeline:
    """Index local documents, retrieve evidence, and return validated claims."""

    def __init__(
        self, index_path=None, *, top_k=6, embedder=gemini_embed,
        generator=groq_generate, embedding_model=None,
        reranker=None, mmr_lambda=None, candidate_k=20, strict_rerank=False,
        context_tokens=None, verify="quotes", cache_size=None,
        trace=False, deadline=90,
        corrective=False, assessor=groq_assess, rewriter=groq_rewrite,
        strategy="standard", planner=groq_plan,
    ):
        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        if embedder is not gemini_embed and (
            not embedding_model or embedding_model == EMBEDDING_MODEL
        ):
            raise ValueError("Set a distinct embedding_model identifier for a custom embedder.")
        self.privacy = privacy_mode()
        if embedder is gemini_embed and embedding_model is None and self.privacy != "cloud":
            embedder = LocalEmbedder()
            embedding_model = embedder.identifier
        if index_path is None:
            index_path = (INDEX_PATH.with_name("qdrant-" + embedder.name)
                          if isinstance(embedder, LocalEmbedder) else INDEX_PATH)
        self.index_path = Path(index_path)
        self.top_k = top_k
        self.chunk_size = CHUNK_SIZE
        self.instructions = ""
        self.answer_mode = None
        self.answer_sources = None
        self.runtime = Runtime(trace, deadline)
        self.runtime.privacy = self.privacy
        if strategy not in ("standard", "graph", "agent", "auto"):
            raise ValueError("Unknown retrieval strategy.")
        if strategy in ("agent", "auto") and corrective:
            raise ValueError("Use agent, auto or corrective retrieval separately.")
        self.adaptive = strategy == "auto" and self.privacy == "private"
        self.strategy = strategy
        self.planner = planner
        self._graph_cache = None
        self.corrective = corrective
        self.assessor = assessor
        self.rewriter = rewriter
        if context_tokens is not None and (type(context_tokens) is not int or context_tokens < 1):
            raise ValueError("context_tokens must be a positive integer.")
        if verify not in ("quotes", "numbers", "semantic"):
            raise ValueError("Unknown verification mode.")
        self.context_tokens = context_tokens
        self.verify = verify
        if type(candidate_k) is not int or candidate_k < 1:
            raise ValueError("candidate_k must be a positive integer.")
        if mmr_lambda is not None and not 0 <= mmr_lambda <= 1:
            raise ValueError("mmr_lambda must be between 0 and 1.")
        if reranker is not None and not callable(reranker):
            raise ValueError("reranker must be callable.")
        self.reranker = reranker
        self.mmr_lambda = mmr_lambda
        self.candidate_k = candidate_k
        self.strict_rerank = strict_rerank
        self.embedder = embedder
        self.generator = generator
        self.embedding_model = embedding_model or EMBEDDING_MODEL
        if cache_size is None:
            import os as environment
            cache_size = int(environment.getenv("DOCGEMS_CACHE_SIZE", "128"))
            if cache_size > 4096:
                raise ValueError("DOCGEMS_CACHE_SIZE must be 0-4096.")
        if type(cache_size) is not int or cache_size < 0:
            raise ValueError("cache_size must be a nonnegative integer.")
        self.store = QdrantStore(self.index_path, self.embedding_model, cache_size)
        if type(reranker) is MiniLM and cache_size:
            self.reranker = cached_scores(reranker, cache_size)
        self.last_index_stats = None

    def _embed(self, text, *, query=False):
        if isinstance(self.embedder, LocalEmbedder):
            vector = self.embedder(text, query=query)
        else:
            vector = list(self.embedder(text))
        if not vector or not all(math.isfinite(value) for value in vector):
            raise ValueError("The embedder returned an empty or non-finite vector.")
        norm = math.hypot(*vector)
        if not norm or not math.isfinite(norm):
            raise ValueError("The embedder returned a vector with invalid length.")
        return [value / norm for value in vector]

    @operation
    def index(self, directory, *, rebuild=False, progress=None):
        """Reuse unchanged embedding inputs and publish a complete generation."""
        directory = Path(directory)
        self.last_index_stats = None
        if not directory.is_dir():
            raise ValueError("Supply an existing document directory.")
        generation, previous = self.store.snapshot(rebuild=rebuild)
        chunks = []
        # Avoid repeating local OCR when other documents in this library change.
        cached_ocr = {}
        for point in previous:
            payload = point.payload
            if ((payload.get("page") or Path(payload["file"]).suffix.lower() in IMAGES) and payload.get("source_hash")
                    and payload.get("chunk_size", CHUNK_SIZE) == self.chunk_size):
                cached_ocr.setdefault((payload["file"], payload["source_hash"]), []).append(payload)
        paths = list(documents(directory))
        for number, path in enumerate(paths):
            if progress:
                progress("Reading files", number, len(paths))
            file = path.relative_to(directory).as_posix()
            source_hash = fingerprint(path)
            if (file, source_hash) in cached_ocr:
                chunks.extend(chunk.copy() for chunk in cached_ocr[file, source_hash])
                continue
            page_starts = []
            text = read_document(path, page_starts=page_starts)
            chunks.extend(dict(chunk, source_hash=source_hash, chunk_size=self.chunk_size)
                          for chunk in chunk_document(text, file, page_starts=page_starts, size=self.chunk_size))
        if not chunks:
            raise RuntimeError("No readable text found in supported files.")
        unchanged = chunks == [p.payload for p in previous]
        # Only reuse passages with known section-aware embedding provenance.
        vectors = {
            sha256(document_input(p.payload).encode()).digest(): p.vector
            for p in previous if "document_version" in p.payload
        }
        embedded = 0
        for number, chunk in enumerate(chunks):
            if progress:
                progress("Embedding passages", number, len(chunks))
            text = document_input(chunk)
            key = sha256(text.encode()).digest()
            if key not in vectors:
                vectors[key] = self._embed(text)
                embedded += 1
            chunk["vector"] = vectors[key]
        if len({len(chunk["vector"]) for chunk in chunks}) != 1:
            raise ValueError("The embedder returned vectors of different dimensions.")
        if progress:
            progress("Publishing index", len(chunks), len(chunks))
        self.store.replace(chunks, expected_generation=generation,
                           only_if_empty=generation is None, unchanged=unchanged)
        self.last_index_stats = dict(embedded=embedded, reused=len(chunks) - embedded,
                                     unchanged=unchanged)
        event("index_stats", **self.last_index_stats)
        return len(chunks)

    def migrate_index(self, source=LEGACY_INDEX_PATH):
        """Import an existing JSON index without requesting new embeddings."""
        try:
            index = json.loads(Path(source).read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise RuntimeError("JSON index missing. Run index to create a Qdrant index.") from error
        except json.JSONDecodeError as error:
            raise RuntimeError("Could not read the JSON index. Rebuild it with index.") from error
        if (not isinstance(index, dict) or index.get("version") != 1
                or index.get("model") != self.embedding_model):
            raise RuntimeError("JSON index format or embedding model does not match.")
        chunks = index.get("chunks")
        if not isinstance(chunks, list) or not chunks:
            raise RuntimeError("The JSON index contains no passages.")
        self.store.replace(chunks, only_if_empty=True)
        return len(chunks)

    @operation
    def retrieve(self, question, *, mode="fallback", files=None):
        """Return the top passages and their query-local citation IDs."""
        question = question.strip()
        if not question:
            raise ValueError("Supply a non-empty question.")
        if self.strategy == "auto":
            question = search_topic(question)
        if files is not None:
            # Graph expansion could leave the requested document set.
            return self._search(question, mode, files)
        if not self.corrective and self.strategy == "standard":
            return self._search(question, mode)

        generation = self.store.generation()
        def search(query):
            seeds = self._search(query, mode)
            if self.strategy == "standard":
                return seeds
            if self.strategy == "auto":
                root = named_seed(query, seeds)
                if not root or self.top_k < 2:
                    event("strategy", selected="standard")
                    return seeds
                with stage("graph_load"):
                    path = self._graph(generation).chain(query, root, self.top_k)
                event("strategy", selected="graph" if path else "standard")
                return path or seeds
            with stage("graph_load"):
                graph = self._graph(generation)
            if self.strategy == "agent":
                return run_agent(query, seeds, graph, lambda q: self._search(q, "bm25"),
                                 self.planner, self.top_k)
            return graph.expand(seeds, self.top_k)

        if self.corrective:
            passages = correct(question, search, self.assessor, self.rewriter, self.top_k)
        else:
            passages = search(question)
        if generation != self.store.generation():
            raise RuntimeError("Index changed during retrieval. Retry the question.")
        return passages

    def _graph(self, generation):
        cached = self._graph_cache
        if cached and cached[0] == generation:
            return cached[1]
        current, points = self.store.snapshot(with_vectors=False)
        if current != generation:
            raise RuntimeError("Index changed during graph loading. Retry the question.")
        graph = PassageGraph(p.payload for p in points)
        self._graph_cache = (generation, graph)
        return graph

    def _search(self, question, mode, files=None):
        def embed_query():
            if isinstance(self.embedder, LocalEmbedder):
                return self._embed(question, query=True)
            return self._embed(f"task: question answering | query: {question}")

        adaptive = self.adaptive and mode == "hybrid" and self.answer_mode != "quick"
        depth = candidate_depth(self.top_k) if adaptive else self.top_k
        if self.reranker is not None or self.mmr_lambda is not None:
            depth = max(depth, self.candidate_k)
        with stage("search"):
            candidates = self.store.search(embed_query, depth, question=question, mode=mode,
                                           include_vectors=self.mmr_lambda is not None, files=files)
        with stage("ranking"):
            pool = prioritize(question, candidates, self.top_k) if adaptive else candidates
            ranked = select_passages(question, pool, self.top_k, self.reranker,
                                     self.mmr_lambda, strict=self.strict_rerank)
        event("retrieval", mode=mode, candidates=len(candidates), selected=len(ranked))
        return [
            {**chunk, "id": f"S{number}"}
            for number, chunk in enumerate(ranked, 1)
        ]

    def _comparison_sources(self, question, mode, selected):
        """Give each explicitly selected file a turn before taking a second passage."""
        from itertools import zip_longest
        generation = self.store.generation()
        ranked = [self._search(search_topic(question), mode, [name]) for name in selected]
        if generation != self.store.generation():
            raise RuntimeError("Index changed during comparison. Retry the question.")
        ordered = [p for group in zip_longest(*ranked) for p in group if p is not None]
        return [dict(p, id=f"S{i}", _comparison=True) for i, p in enumerate(
            ordered[:max(self.top_k, len(selected))], 1)]

    @operation
    def ask(self, question, *, mode="fallback", files=None):
        """Generate claims and keep only those with verifiable quotes."""
        question = question.strip()
        from .routing import NoModelCapacity, for_question
        with for_question(question, self.answer_mode):
            selected = list(dict.fromkeys(files or []))
            comparing = (self.privacy == "private" and 2 <= len(selected) <= 6
                         and COMPARISON.search(question))
            passages = (self._comparison_sources(question, mode, selected) if comparing
                        else self.retrieve(question, mode=mode, files=files))
            if self.answer_sources is not None:
                # Only the request-local chat copy collects excerpts. Never widen file scope.
                topic = search_topic(question)
                self.answer_sources.clear()
                if terms(topic):
                    self.answer_sources.extend(p for p in passages if relevant(topic, visible_text(p["text"])))
            try:
                if comparing and {p["file"] for p in passages} != set(selected):
                    event("abstain", reason="missing_document")
                    return []
                claims = self.answer_passages(question, passages)
                if comparing and claims:
                    cited = {ref["file"] for claim in claims for ref in claim["citations"]}
                    if cited != set(selected):
                        event("abstain", reason="incomplete_comparison")
                        return []
                return claims
            except NoModelCapacity:
                if not self.answer_sources:
                    raise
                check_time()
                event("abstain", reason="local_capacity")
                event("fallback", reason="local_capacity")
                return []

    @operation
    def answer_passages(self, question, passages):
        """Generate and validate against an already retrieved ranking."""
        chain = any(p.get("_chain") for p in passages)
        prompt = question
        if self.instructions:
            prompt = json.dumps({"question": question, "workspace_preferences": self.instructions},
                                ensure_ascii=False)
        comparison = any(p.get("_comparison") for p in passages)
        direct = direct_evidence(question, passages) if self.answer_mode and not chain and not comparison else None
        if self.answer_mode and direct is None:
            required = {p["file"] for p in passages} if comparison else set()
            passages = fit_evidence(prompt, passages, self.answer_mode, question=question)
            if required and required != {p["file"] for p in passages}:
                event("abstain", reason="comparison_context")
                return []
        if passages and self.context_tokens is not None:
            fitted = fit_context(question, passages, self.context_tokens)
            if (chain or comparison or self.corrective or self.strategy == "agent") and len(fitted) != len(passages):
                event("abstain", reason="context_limit")
                return []
            passages = fitted
        if not passages:
            event("abstain", reason="no_passages")
            return []
        if self.strategy == "auto" and not relevant(question, " ".join(visible_text(p["text"]) for p in passages)):
            event("abstain", reason="question_coverage")
            return []
        if direct is not None:
            event("direct_evidence", selected=len(direct))
            output = {"claims": [{"text": quote, "evidence": [{"id": source, "quote": quote}]}
                                 for source, quote in direct]}
        else:
            with stage("generation"):
                output = self.generator(prompt, [passage.copy() for passage in passages])
        raw = output.get("claims") if isinstance(output, dict) else None
        claims = validate_claims(output, passages)
        if self.strategy == "auto":
            if not claims:
                reason = "invalid_citation" if raw else "no_support"
                event("abstain", reason="ambiguous_lookup" if direct == [] else reason)
                return []
            sources = {p["id"]: visible_text(p["text"]) for p in passages}
            accepted = []
            rejected = set()
            for claim in claims:
                issue = claim_issue(claim)
                if not issue and not all(visible_text(ref["quote"]).strip() and
                        intact_quote(visible_text(ref["quote"]), sources[ref["id"]])
                        for ref in claim["citations"]):
                    issue = "incomplete_quote"
                if issue:
                    rejected.add(issue)
                else:
                    accepted.append(claim)
            if not accepted:
                event("abstain", reason=next(iter(rejected)) if len(rejected) == 1 else "unsupported_claim")
                return []
            claims = accepted
        elif self.verify != "quotes":
            claims = [c for c in claims if quantities_supported(c)]
        if claims and self.verify == "semantic":
            with stage("verification"):
                labels = groq_verify(claims, passages)
            claims = [c for c, label in zip(claims, labels, strict=True) if label == "supported"]
            if not claims:
                event("abstain", reason="unsupported_claim")
                return []
        if self.strategy == "auto":
            citations = [ref for c in claims for ref in c["citations"]]
            if comparison:
                # Verbatim, attributed lines may differ between files. A conflict
                # inside one source still prevents an unqualified comparison.
                if any(len(c["citations"]) != 1 or c["text"] != c["citations"][0]["quote"]
                       for c in claims):
                    event("abstain", reason="incomplete_comparison")
                    return []
                groups = [([ref for ref in citations if ref["file"] == file],
                           [p for p in passages if p["file"] == file])
                          for file in {ref["file"] for ref in citations}]
            else:
                groups = [(citations, passages)]
            for refs, rows in groups:
                if conflicting_amounts(refs, rows):
                    event("abstain", reason="conflicting_amounts")
                    return []
                if conflicting_rules(refs, rows):
                    event("abstain", reason="conflicting_rules")
                    return []
            if chain and any(not any(
                ref["id"] == p["id"] and p.get("_bridge", "") in ref["quote"]
                for ref in citations
            ) for p in passages):
                event("abstain", reason="incomplete_chain")
                return []
            if not relevant(question, " ".join(visible_text(c["quote"]) for c in citations)):
                event("abstain", reason="citation_coverage")
                return []
        if self.answer_mode == "deep" and isinstance(raw, list) and len(raw) != len(claims):
            event("abstain", reason="partial_support")
            return []
        event("claims", generated=len(raw) if isinstance(raw, list) else 0, accepted=len(claims))
        return claims
