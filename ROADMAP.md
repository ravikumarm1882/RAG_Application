# RAG implementation roadmap

Review each phase after its tests pass. Keep the default CLI behavior stable while comparing new strategies.

1. **Retrieval evaluation (reviewed).** Use the labeled policy questions, evidence line recall, MRR, negative empty rate and P95. Verify ranking with multiple passages in tests.
2. **Hybrid retrieval (v0.3.0).** Fuse dense and BM25 ranks using stable passage identifiers. Compare modes on a multi-passage fixture and test provider outages.
3. **Document structure (v0.3.0).** Split Markdown by section, preserve line references and parent metadata, then rerun the benchmark.
4. **Reranking (v0.4.0).** Compare a local cross-encoder and diversity selection against fusion for quality and latency.
5. **Evidence checks (v0.5.0).** Budget context, verify claim support and test unsupported numbers and contradictory evidence.
6. **Index efficiency (v0.6.0).** Cache embeddings by model and content hash. Test incremental edits, deletions and atomic replacement.
7. **Reliability (v0.7.0).** Add privacy-aware tracing, bounded retries, deadlines and circuit breakers. Test simulated failures.
8. **Corrective retrieval (v0.8.0).** Decompose complex queries and retry weak evidence within a fixed budget. Evaluate abstention.
9. **Service layer (v0.9.0).** Add an API, concurrency controls and access checks. Test isolation and load.
10. **Graph and agent experiments (v1.0.0, reviewed in Phase 15).** Use automatic traversal for a single unambiguous path. Keep the planner opt-in. See the [review and evidence](EVALUATION.md#graph-and-agent-review).

## DocGems application

[Release history](CHANGELOG.md) covers the product features delivered through v1.17.0.

| Release | Delivered capability |
| --- | --- |
| v1.0.0 | Linked-document retrieval with graph and agent options |
| v1.1.0 | Evaluation reports for ranking, grounding, robustness and cost |
| v1.2.0 | Evaluation dashboard, historical comparisons and CI regression checks |
| v1.3.0 | Authenticated document search in the browser |
| v1.4.0 | Browser sessions over HTTPS and loopback development access |
| v1.5.0 / v1.5.1 | Chat, uploads, background indexing, DocGems branding and PDF page citations |
| v1.6.0 | Private local embeddings and Ollama generation by default |
| v1.7.0 | Google sign-in, invitations and account roles |
| v1.8.0 | Per-account document libraries and indexes |
| v1.9.0 | Private chat history |
| v1.10.0 | Per-user quotas and usage reporting |
| v1.11.0 | Admin portal and account controls |
| v1.12.0 | Session management, retention, encrypted export and account deletion |
| v1.13.0 | Organization, previews, OCR, version restoration and file-scoped chat |

14. **Advanced chat (v1.14.0).** Branch, edit and regenerate saved messages, search and organize chats, suggest follow-ups, stop requests, export transcripts and collect feedback. See the [upgrade guide](ACCOUNTS.md#advanced-chat-in-v1140).
15. **RAG intelligence and accuracy (v1.15.0).** Added automatic link traversal, evidence checks, confidence labels, precise citation locations and new labeled evaluations. See the [graph and agent review](EVALUATION.md#graph-and-agent-review).
16. **Knowledge bases and workspaces (v1.16.0).** Isolate documents, chats, instructions and indexes by workspace. Choose or create a destination during upload, search across collections and transfer knowledge bases with portable ZIPs. See the [workspace guide](ACCOUNTS.md#knowledge-bases-and-workspaces).
17. **Document intelligence (v1.17.0).** Added document summaries, comparison, table and fact extraction, multilingual learning tools, Office formats, image OCR and optional local vision. See [the tool guide](README.md#document-intelligence).
18. **External data connectors (planned).** Connect document sources and synchronize selected content into workspaces.

## Privacy and account lifecycle releases

Each version has its own branch and review. Only the current branch is created before its review. Phase 18 remains separate.

| Version | Branch | Scope | Status |
| --- | --- | --- | --- |
| 1.17.1 | `feature/v1.17.1-privacy-retention` | Retention defaults, preview, reminders and startup cleanup | Released |
| 1.17.2 | `feature/v1.17.2-account-deletion` | Account deletion, Supabase Auth cleanup, retries and re-registration policy | Released |
| 1.17.3 | `feature/v1.17.3-document-encryption` | Document encryption, migration and key management | Released |
| 1.17.4 | `feature/v1.17.4-chat-encryption` | Chat and sensitive database field encryption | Released |
| 1.17.5 | `feature/v1.17.5-privacy-administration` | Privacy administration, audit pseudonymization and cleanup monitoring | Released |

Production readiness also covers encrypted infrastructure, managed keys and the backup lifecycle. Review the hosting environment separately.

## Personalized Private AI

**v1.18.1 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.18.1)** on `feature/v1.18.1-answer-modes`. [Quick, Balanced and Deep Research](ANSWER_MODES.md) add per-request depth, selective ranking, evidence budgets and a chat override. Model routing and user-selectable external AI remain future work.

**v1.18.0 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.18.0)** on `feature/v1.18.0-user-preferences`. Account preferences, request-specific writing and search settings, temporary replies, reader appearance, inline help and the [user guide](USER_PREFERENCES.md).

## Retrieval performance

**v1.17.6 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.17.6)** on `feat/retrieval-latency`. Cached hybrid search, MiniLM score reuse, optional HNSW and local inference timings are implemented. [Benchmark results](LATENCY.md) include the remaining comparison error. Validate recall on larger representative collections before enabling approximate search by default.

Follow the [release and approval process](RELEASING.md) for every phase.
