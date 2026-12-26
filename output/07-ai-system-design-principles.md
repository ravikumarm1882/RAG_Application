# AI system design principles

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Principle map

```mermaid
mindmap
  root((DocGems AI design))
    Evidence-first
      Exact quotes
      Passage IDs
      Source locations
      No unsupported claims
    Privacy and policy
      Private / hybrid / cloud
      Loopback Ollama
      Explicit external consent
      Separate data boundaries
    Retrieval quality
      BM25
      Dense vectors
      Reciprocal rank fusion
      Adaptive literal ranking
      Graph and auto paths
    Output refinement
      Context budgeting
      Claim validation
      Number checks
      Semantic checks
      Safe abstention
    Resilience
      Provider retry
      Circuit breaker
      Request deadlines
      Local model fallback
      Queue and worker recovery
    Isolation
      Tenant keys
      Account UUID
      Workspace UUID
      File selection
      Database row security
    Operability
      Trace events
      Metrics
      Monitoring
      Backup and restore
      Rehearsed recovery
```

## Principle-to-implementation map

| Principle | Applied behavior | Implementation evidence |
| --- | --- | --- |
| Evidence before fluency | Generate claims only from retrieved passages; require exact quote evidence; reject unknown IDs | `pipeline.validate_claims`, `grounding.py`, `ANSWER_VERIFICATION.md` |
| Fail closed | Empty or malformed evidence produces `insufficient_evidence`, not a confident guess | `RAGPipeline.ask`, `runtime.answer_review`, `ANSWER_VERIFICATION.md` |
| Policy separation | Privacy mode controls model calls; retrieval remains independent | `local_ai.privacy_mode`, `providers.py`, `README.md` |
| Least data exposure | Private mode uses local embeddings and Ollama; external providers require opt-in | `local_ai.py`, `providers.py`, `QDRANT_CLOUD.md` |
| Retrieval diversity | Dense, lexical, hybrid, graph, agent, and automatic strategies are distinct | `store.py`, `graph.py`, `adaptive.py`, `pipeline.py` |
| Bounded work | Request deadlines, queue limits, inference slots, model output budgets, and step limits | `runtime.py`, `api.py`, `local_ai.py`, `graph.py` |
| Reproducible quality | Fixed synthetic cases, frozen baselines, CI thresholds, and reports | `EVALUATION.md`, `quality/`, `.github/workflows/rag-quality.yml` |
| Operational recovery | Atomic generation publication, lock coordination, worker retries, encrypted backups | `store.py`, `job_queue.py`, `index_worker.py`, `recovery.py` |
| Tenant isolation | Account/workspace UUIDs, scoped indexes, database grants, and RLS | `accounts.py`, `workspaces.py`, `organizations.py`, migrations |

## AI decision flow

```mermaid
flowchart TD
    Q[Question + selected files + preferences] --> SCOPE[Resolve account, workspace, and file scope]
    SCOPE --> PLAN[Choose search mode and answer mode]
    PLAN --> RETRIEVE[Retrieve candidate passages]
    RETRIEVE --> ADAPT[Adaptive literal ranking / graph / correction]
    ADAPT --> FIT[Fit evidence to context budget]
    FIT --> DIRECT{Direct quote answer?}
    DIRECT -->|Yes| QUOTE[Return direct evidence]
    DIRECT -->|No| MODEL[Call approved local or external model]
    MODEL --> STRUCT[Parse strict structured claims]
    STRUCT --> CHECK[Validate IDs and exact quotes]
    CHECK --> VERIFY[Check quantities, rules, conflicts, coverage]
    VERIFY --> ACCEPT{All required claims accepted?}
    ACCEPT -->|Yes| ANSWER[Return cited answer]
    ACCEPT -->|No, partial allowed| PARTIAL[Return accepted claims + omitted count]
    ACCEPT -->|No, deep/comparison policy| ABSTAIN[Withhold answer + reason]
```

## Evidence checks by task

| Task | Where the evidence comes from | Review action |
| --- | --- | --- |
| Generated answer | Retrieved passages and validated quotes | Read the surrounding conditions and exceptions. |
| Local report | Original sentences from the selected indexed files | Expand each citation. A focus phrase may exclude relevant synonyms. |
| Chart analysis | Numeric table cells in source order | Check skipped cells, percentages and duplicate totals. |
| Duplicate review | Shared three-word sequences | Compare originals before acting. A shared template can produce a high score. |

Local tools make no generation request. Existing embedding and storage choices still determine where indexed data is processed. See [document tools](../DOCUMENT_PRODUCTIVITY.md).

## Guardrail pattern

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant P as RAGPipeline
    participant R as Retriever
    participant G as Generator
    participant V as Verifier

    C->>A: Question + scope
    A->>P: Authorized request
    P->>R: Retrieve evidence
    R-->>P: Passages with IDs and locations
    P->>G: Question + selected evidence
    G-->>P: Structured claims and quotes
    P->>V: Validate provenance and reasoning
    alt Valid
        V-->>P: Accepted claims
        P-->>A: Answer + citations
    else Invalid / incomplete
        V-->>P: Rejection reason
        P-->>A: Partial answer or abstention
    end
    A-->>C: Safe response
```

## Tradeoffs deliberately made

- Embedded Qdrant is the default for simplicity and host-local data; Qdrant Cloud is opt-in.
- Local CPU embeddings and Ollama prioritize privacy, but require model artifacts and host capacity.
- Exact quote validation improves provenance but can reject valid paraphrases.
- Deep Research and comparison policies are stricter than Quick or partial-answer modes.
- A one-process local writer and a durable queue both exist because development simplicity and hosted coordination have different needs.
- Monitoring detects service health and resource pressure; it does not prove answer quality.
