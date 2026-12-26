# RAG data pipeline: input, embeddings, retrieval, and output

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## End-to-end pipeline

```mermaid
flowchart LR
    INPUT[Question + files + settings] --> PREP[Input normalization]
    PREP --> TOK[Tokenization / term extraction]
    TOK --> QUERY[Query embedding or lexical terms]
    QUERY --> RET[Candidate retrieval]
    RET --> RANK[Adaptive / rerank / MMR]
    RANK --> BUDGET[Context token budget]
    BUDGET --> MODEL[Local or external generator]
    MODEL --> STRUCT[Strict structured claims]
    STRUCT --> VERIFY[Quote / number / semantic validation]
    VERIFY --> OUT[Answer + citations or abstention]

    FILES[Source files] --> EXTRACT[Format extraction]
    EXTRACT --> CHUNK[Section-aware chunking]
    CHUNK --> HASH[Content / source hash]
    HASH --> EMB[Document embedding]
    EMB --> VECTOR[(Qdrant passages)]
    VECTOR --> RET
```

## Input refinement

```mermaid
flowchart TD
    RAW[Raw question] --> CLEAN[Trim, length and schema validation]
    CLEAN --> PREF[Apply profile / workspace / one-question preferences]
    PREF --> MODE[Choose quick / balanced / deep / compare]
    MODE --> SEARCH[Choose BM25 / dense / hybrid / fallback]
    SEARCH --> FILES[Resolve selected files and workspace scope]
    FILES --> DEADLINE[Attach request deadline and trace context]
    DEADLINE --> READY[Authorized retrieval request]

    DOC[Uploaded source] --> FORMAT[Detect format]
    FORMAT --> TEXT[Extract text / tables / OCR]
    TEXT --> SECTION[Preserve headings and page/line metadata]
    SECTION --> CHUNK[Split to bounded passages]
    CHUNK --> META[Add source hash, section, parent, child, version]
```

## Tokenization and embedding details

| Stage | Current behavior |
| --- | --- |
| Lexical tokenization | BM25 uses case-folded word tokens and term frequencies |
| Local tokenizer | Hugging Face `tokenizers` loads pinned `tokenizer.json`; truncation is 512 tokens |
| Long text | Overflow windows are encoded; vectors from all windows are averaged |
| BGE pooling | First-token pooled state from the ONNX output |
| E5 pooling | Mean pooling across token states |
| Query prefix | E5 uses `query: `; BGE uses a sentence representation instruction |
| Passage prefix | E5 uses `passage: `; BGE uses no prefix |
| Normalization | Every embedding is normalized to unit length before similarity |
| Embedding input | Filename, section path, and passage text are included for provenance-aware reuse |
| Model identity | Embedding model name, revision, quantization, and index model metadata must match |

```mermaid
sequenceDiagram
    participant T as Tokenizer
    participant O as ONNX Runtime
    participant P as Pipeline
    participant V as Vector store

    P->>T: Prefix + text
    T-->>P: Main tokens + overflow windows
    loop Each window
        P->>O: input_ids, attention_mask, token_type_ids
        O-->>P: Hidden states
    end
    P->>P: Pool and average windows
    P->>P: L2 normalize
    P->>V: Store vector + source payload
```

## Retrieval strategies

```mermaid
flowchart TD
    R[Retrieval request] --> MODE{Mode}
    MODE -->|bm25| BM[Keyword score]
    MODE -->|dense| DN[Vector similarity]
    MODE -->|fallback| FB[Vector, then BM25 on failure / empty]
    MODE -->|hybrid| HY[Vector + BM25 reciprocal rank fusion]

    HY --> ADAPT[Adaptive literal ranking]
    BM --> ADAPT
    DN --> ADAPT
    FB --> ADAPT

    ADAPT --> STRAT{Strategy}
    STRAT -->|standard| STD[Ranked passages]
    STRAT -->|graph| GR[Seed + up to two link hops]
    STRAT -->|agent| AG[Bounded planner actions]
    STRAT -->|auto| AUTO[Unambiguous linked path / standard fallback]

    STD --> SELECT[Top-k / rerank / MMR]
    GR --> SELECT
    AG --> SELECT
    AUTO --> SELECT
```

## Generation and output refinement

```mermaid
flowchart TD
    E[Selected evidence] --> FIT[Fit to context token budget]
    FIT --> PROMPT[Build structured generation prompt]
    PROMPT --> ROUTE{Model route}
    ROUTE -->|Private| OLL[Ollama]
    ROUTE -->|Hybrid| GROQ[Groq generation]
    ROUTE -->|Cloud| GEM[Gemini generation / Groq answer]
    OLL --> JSON[Strict JSON claims]
    GROQ --> JSON
    GEM --> JSON
    JSON --> PROV[Check passage IDs and exact quotes]
    PROV --> RULES[Check quantities, dates, negation, conflicts, coverage]
    RULES --> POLICY{Mode policy}
    POLICY -->|Quick / balanced| PARTIAL[Keep accepted claims]
    POLICY -->|Deep / compare| STRICT[Withhold all on a required failure]
    PARTIAL --> RESPONSE[Answer + citations + review]
    STRICT --> RESPONSE
```

## Output contract

| Field | Meaning |
| --- | --- |
| `status` | `answered` or `insufficient_evidence` |
| `claims` | Accepted claim text and citation list |
| `citations` | Passage ID, file, line/page, exact quote, source hash |
| `review.reason` | Verification failure category when available |
| `review.omitted` | Number of proposed claims removed in partial mode |
| `passages` | Optional retrieved evidence for matching-passage responses |
| `evidence_confidence` | Direct or partial evidence confidence label |

## Document analysis alongside chat

```mermaid
flowchart TD
    A[Select up to six files] --> B[Check workspace membership and file selection]
    B --> C{Analysis type}
    C -->|Text| D[Read indexed passages and verify fingerprints]
    D --> E[Find fields, dates and representative sentences]
    E --> F[Findings with source quotes]
    C -->|Table| G[Read source rows]
    G --> H[Group numeric values by unit]
    H --> I[Chart and source rows]
    F --> J[Review or export]
    I --> J
```

A changed text source returns HTTP 409 until reindexed. For an example, select two contracts and run **Timeline**. Check the normalized dates against their original sentences. Then run **Citation-backed report** to include actions, conditions and fields. Direct downloads rerun the selection, so check which document versions are current. See [formats and limits](../DOCUMENT_PRODUCTIVITY.md).

## Known limits

- Exact quote checks improve traceability but can reject valid paraphrases.
- A correct retrieval does not prove that the source answers the question.
- Local tokenizers and ONNX models may truncate or miss complex table structure.
- Hybrid ranking can only promote candidates already in the candidate pool.
- Semantic verification is a model-assisted check, not a proof of entailment.
- Language quality, OCR, and complex tables require separate human and fixture validation.
