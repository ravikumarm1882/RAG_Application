# Testing and quality

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Test pyramid and evidence

```mermaid
flowchart TB
    UNIT[Unit tests] --> API[API and request tests]
    API --> DB[Disposable PostgreSQL integration]
    DB --> VECTOR[Disposable Qdrant isolation]
    VECTOR --> BROWSER[Playwright desktop / mobile]
    BROWSER --> QUALITY[Offline RAG quality and thresholds]
    QUALITY --> RECOVERY[Backup / restore rehearsal]
    RECOVERY --> RELEASE[Release metadata / package / container]
```

## Test inventory by responsibility

| Test area | Representative files | What it protects |
| --- | --- | --- |
| API and auth | `test_api.py`, `test_auth.py`, `test_accounts.py` | Request schemas, bearer auth, tenant isolation, login, session, account deletion |
| Retrieval | `test_retrieval.py`, `test_hybrid.py`, `test_ranking.py`, `test_graph.py`, `test_adaptive.py` | Dense/BM25/hybrid, fusion, graph, adaptive ranking |
| Chunking and formats | `test_chunking.py`, `test_library.py`, `test_document_crypto.py` | Chunk boundaries, source metadata, formats, encryption |
| Answer behavior | `test_answer_modes.py`, `test_customization.py`, `test_grounding.py`, `test_verification.py` | Modes, presentation, claim grounding, verification |
| Routing and inference | `test_routing.py`, `test_inference.py`, `test_local_ai.py`, `test_model_management.py` | Model choice, capacity, retry, Ollama/ONNX behavior |
| Accounts and organizations | `test_accounts.py`, `test_oracle_staging.py`, `test_service_profiles.py` | Supabase, workspaces, organizations, hosted profile |
| Productivity | `test_library.py`, `test_accounts.py` | Export parsing, literal spreadsheet values, stale sources and same-name workspace isolation |
| Delivery and workers | `test_accounts.py`, `test_storage_workers.py` | Notification preferences, mocked provider retries, recovery and encrypted replicas |
| Operations | `test_operations.py`, `test_cloud_check.py`, `test_vector_cloud.py` | Monitoring, readiness, vector cloud, recovery |
| Release | `test_release_tags.py`, `test_launcher.py`, `test_runtime.py` | Tags, launcher, deadlines, cancellation |

## Quality gate

```mermaid
flowchart LR
    DATA[Tracked datasets] --> RUN[Offline evaluation]
    RUN --> METRICS[Recall / MRR / entailment / citations]
    METRICS --> RULES[quality/ci.json thresholds]
    RULES --> BASE[quality/baseline.json]
    BASE --> GATE{Regression gate}
    GATE -->|Pass| ART[rag-quality artifact]
    GATE -->|Fail| STOP[Block merge / review]
    ART --> DASH[Static dashboard]
```

## CI workflow

```mermaid
sequenceDiagram
    participant PR as Pull request / main
    participant CI as GitHub Actions
    participant PG as PostgreSQL 17
    participant QD as Qdrant
    participant TEST as Tests and benchmarks
    participant ART as Artifact

    PR->>CI: Checkout / setup Python 3.13
    CI->>PG: Start disposable database
    CI->>QD: Start disposable vector server
    CI->>TEST: Unit, API, account, vector tests
    CI->>TEST: Recall, verification, comparison, inference, UI
    CI->>TEST: Offline evaluation and quality gate
    TEST-->>ART: JSON, CSV, dashboard, timing reports
    CI-->>PR: Pass / fail status
```

## Quality dimensions

| Dimension | Test / metric |
| --- | --- |
| Retrieval | Line recall, passage recall, hit, precision, MRR, MAP, NDCG |
| Answering | Exact match, token F1, reference similarity, entailment |
| Citation | Validity, completeness, precision, line recall |
| Grounding | Faithfulness, unsupported claim rate, abstention accuracy |
| Robustness | Perturbation pairs, canary leak, unsupported questions |
| Reliability | Error rate, provider attempts, retries, fallbacks |
| Performance | P50/P95/P99 retrieval, generation, TTFT, workspace timing |
| Resource | Inference wait, capacity timeout, memory / CPU observations |
| Recovery | Archive authentication, restore, session exclusion, workspace denial |

## Local commands

```powershell
python -m unittest discover -s tests -v
python -m scripts.check_answer_ui
python -m scripts.check_productivity_ui
python -m scripts.check_workspace
python -m scripts.recall --check
python -m scripts.compare_documents
python -m scripts.check_verification
python -m scripts.inference_load
python -m scripts.benchmark_workspace
python scripts/check_release.py
```

## Release evidence

The [v1.20.5 quality run](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52006535644) includes synthetic browser checks. The document tool fixture exercises the real local API, renders chart data and downloads PDF, Word and Excel files. The [container run](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52006535655) covers both CPU architectures and a disposable recovery drill. Reproduce the checks with the [test guide](05-testing-overview.md).

## Validation limits

- CI uses synthetic and bundled data; it does not establish production answer quality.
- Browser fixtures use intercepted responses and representative viewports.
- Live Supabase, Google OAuth, SMTP, OCI Vault, GPU routing, and hosted restore remain explicitly unverified until the roadmap checkpoint says otherwise.
- Timing results are informational and runner-dependent.
- A passing quality gate is a regression check, not a claim of universal accuracy.
