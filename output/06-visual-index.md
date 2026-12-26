# DocGems visual system design suite

This suite turns the repository's architecture, AI behavior, data flow, testing, security, deployment, and current development state into pictorial documents. It is based on the project guides, source modules, migrations, tests, Compose files, Dockerfile, and GitHub workflows.

## Where to start

- **Using DocGems** — [Overview](01-overview-and-architecture.md) and [document productivity](../DOCUMENT_PRODUCTIVITY.md).
- **Developing locally** — [Design](02-design-and-concepts.md), [Windows setup](03-development-guide.md) and [testing](05-testing-overview.md).
- **Operating a hosted workspace** — [Supabase setup](04-supabase-postgres-auth-setup.md), [storage](../DOCUMENT_OPERATIONS.md) and [notifications](../NOTIFICATIONS.md).

## Document map

| Document | Primary audience | What it shows |
| --- | --- | --- |
| [AI system design principles](07-ai-system-design-principles.md) | Architects, reviewers | Evidence-first, privacy, validation, resilience, isolation, and operational principles |
| [Technology stack and architecture](08-tech-stack-and-architecture.md) | Engineers, leads | Layers, components, runtime boundaries, interfaces, and service topology |
| [RAG data pipeline](09-rag-data-pipeline.md) | AI/ML and backend engineers | Input refinement, tokenization, chunking, embeddings, retrieval, reranking, generation, and output validation |
| [Databases, vectors, and storage](10-databases-vectors-storage.md) | Platform and data engineers | PostgreSQL, Qdrant, filesystem, OCI object storage, encryption, generations, and jobs |
| [Testing and quality](11-testing-and-quality.md) | QA and release engineers | Unit, integration, browser, quality, benchmark, recovery, and CI coverage |
| [Deployment, cloud, and Docker](12-deployment-cloud-docker.md) | DevOps and operators | Windows, Docker, Compose, Oracle staging, Caddy, systemd, secrets, monitoring, and recovery |
| [Current development phase](13-current-development-phase.md) | Maintainers and product leads | Released features, staging checks and the next planned milestone |

## Whole-project picture

```mermaid
flowchart LR
    U[User / Browser / CLI] -->|Question, files, preferences| API[FastAPI application]
    API --> AUTH[Identity and authorization]
    API --> LIB[Library and workspace]
    API --> RAG[RAG pipeline]
    LIB --> STUDIO[Document intelligence]
    STUDIO --> EXPORT[PDF, Word, Excel or JSON]
    API --> INBOX[Account notifications]
    INBOX --> MAIL[Optional Resend delivery]
    LIB --> FS[Document filesystem]
    LIB --> JOB[Durable document jobs]
    RAG --> EMB[Local or cloud embeddings]
    RAG --> RET[BM25, dense, hybrid, graph, agent, auto]
    RET --> VEC[Embedded or cloud Qdrant]
    RAG --> GEN[Local Ollama or external provider]
    RAG --> VER[Quote, number, semantic verification]
    AUTH --> PG[(PostgreSQL / Supabase)]
    FS --> ENC[Document encryption / OCI]
    VEC --> BACKUP[Encrypted backup / restore]
    API --> OPS[Monitoring, alerts, recovery]
    OPS --> USER[Verified answer or safe abstention]
```

## Evidence basis

The suite references the repository's main guides and implementation surfaces:

- Product and architecture: [README](../README.md), [framework guide](../FRAMEWORK_GUIDE.md), [workspace redesign](../SAAS_REDESIGN.md), [accounts](../ACCOUNTS.md), [organizations](../ORGANIZATIONS.md), [commercial readiness](../COMMERCIAL_READINESS.md).
- AI behavior: [advanced retrieval](../ADVANCED_RETRIEVAL.md), [answer modes](../ANSWER_MODES.md), [answer customization](../ANSWER_CUSTOMIZATION.md), [answer verification](../ANSWER_VERIFICATION.md), [multi-document](../MULTI_DOCUMENT.md), [model routing](../MODEL_ROUTING.md), [inference controls](../INFERENCE.md), [local models](../LOCAL_MODELS.md).
- User experience and account: [accessibility](../ACCESSIBILITY.md), [session management](../SESSION_MANAGEMENT.md), [sign-in audit](../SIGN_IN_AUDIT.md), [user preferences](../USER_PREFERENCES.md), [workspace preferences](../WORKSPACE_PREFERENCES.md).
- Data and operations: [performance](../PERFORMANCE.md), [operations](../OPERATIONS.md), [Qdrant Cloud](../QDRANT_CLOUD.md), [cloud readiness](../CLOUD_READINESS.md), [Oracle staging](../ORACLE_STAGING.md), [Docker lab](../DOCKER_LAB.md).
- Quality and release: [evaluation](../EVALUATION.md), [latency](../LATENCY.md), [releasing](../RELEASING.md), [changelog](../CHANGELOG.md), [roadmap](../ROADMAP.md), [project continuity](../AGENTS.md).
- Existing output: [overview](01-overview-and-architecture.md), [design](02-design-and-concepts.md), [development](03-development-guide.md), [Supabase setup](04-supabase-postgres-auth-setup.md), [testing](05-testing-overview.md).

The repository also contains source modules under `rag_training/`, ordered SQL migrations under `migrations/`, test fixtures under `tests/`, deployment templates under `deploy/`, and CI workflows under `.github/workflows/`.

Use the tracked [observatory guide](../docs/observatory.md) for demonstrations. Keep private uploads outside the published documentation.

## Reading rules

- "Private" means the configured local AI policy. It does not mean the host is automatically encrypted or that every OS process is isolated.
- "Hybrid" has two meanings: hybrid retrieval combines keyword and vector ranking; hybrid AI mode keeps embeddings local but sends generation inputs to Groq.
- "Cloud" may refer to cloud inference, Qdrant Cloud vector storage, or hosted infrastructure. These are separate choices.
- A diagram describes intended behavior and verified code paths. Live hosted acceptance remains subject to the roadmap's stated limitations.
