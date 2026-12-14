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
10. **Graph and agent experiments (v1.0.0, reviewed in Phase 15).** Compare bounded multi-hop retrieval with the simpler baseline on linked documents.

## DocGems application

[Release history](CHANGELOG.md) covers the product features delivered through v1.17.0.

14. **Advanced chat (v1.14.0).** Branch, edit and regenerate saved messages, search and organize chats, suggest follow-ups, stop requests, export transcripts and collect feedback. See the [upgrade guide](ACCOUNTS.md#advanced-chat-in-v1140).
15. **RAG intelligence and accuracy (v1.15.0).** Added automatic link traversal, evidence checks, confidence labels, precise citation locations and new labeled evaluations. See the [graph and agent review](EVALUATION.md#graph-and-agent-review).
16. **Knowledge bases and workspaces (v1.16.0).** Isolate documents, chats, instructions and indexes by workspace. Choose or create a destination during upload, search across collections and transfer knowledge bases with portable ZIPs. See the [workspace guide](ACCOUNTS.md#knowledge-bases-and-workspaces).
17. **Document intelligence (v1.17.0, pending approval).** Add document summaries, comparison, table and fact extraction, multilingual learning tools, Office formats, image OCR and optional local vision. See [the tool guide](README.md#document-intelligence).
18. **External data connectors (planned).** Connect document sources and synchronize selected content into workspaces.

Follow the [release and approval process](RELEASING.md) for every phase.
