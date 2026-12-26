# Technology stack and architecture

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Layered stack

```mermaid
flowchart TB
    subgraph Presentation
        UI[Browser HTML / CSS / JavaScript]
        CLI[rag-training CLI]
        API_DOC[OpenAPI / Swagger]
    end

    subgraph Application
        FAST[FastAPI + Starlette]
        PYD[Pydantic schemas]
        ASGI[Uvicorn ASGI]
        THREAD[Thread pool + bounded admission]
    end

    subgraph Domain
        PIPE[RAGPipeline]
        LIB[Library / catalog / workspaces]
        ACC[Accounts / auth / privacy]
        ORG[Organizations / teams]
        JOB[Document jobs / workers]
        OPS[Monitoring / recovery]
    end

    subgraph AI and retrieval
        LOCAL[ONNX Runtime + Tokenizers]
        OLL[Ollama structured JSON]
        PROVIDER[Gemini / Groq adapters]
        QDR[Qdrant client]
        BM25[BM25 + reciprocal rank fusion]
        RANK[MiniLM / MMR / adaptive ranking]
    end

    subgraph Data and infrastructure
        PG[(PostgreSQL / Supabase)]
        VECTOR[(Embedded or cloud Qdrant)]
        FS[(Persistent filesystem / .rag)]
        OCI[OCI Object Storage]
        DOCKER[Docker / Compose]
        CADDY[Caddy HTTPS]
        SYSTEMD[systemd service]
    end

    UI --> FAST
    CLI --> PIPE
    API_DOC --> FAST
    FAST --> PYD
    FAST --> ASGI
    FAST --> THREAD
    FAST --> DOMAIN
    DOMAIN --> PIPE
    DOMAIN --> LIB
    DOMAIN --> ACC
    DOMAIN --> ORG
    DOMAIN --> JOB
    DOMAIN --> OPS
    PIPE --> LOCAL
    PIPE --> OLL
    PIPE --> PROVIDER
    PIPE --> QDR
    PIPE --> BM25
    PIPE --> RANK
    ACC --> PG
    LIB --> FS
    JOB --> FS
    QDR --> VECTOR
    LIB --> OCI
    DOCKER --> FAST
    CADDY --> FAST
    SYSTEMD --> FAST
```

## Runtime architecture

```mermaid
flowchart LR
    subgraph Client
        BROWSER[Browser UI]
        CLIENT[API client]
        TERMINAL[CLI]
    end

    subgraph Edge
        CADDY[Caddy reverse proxy]
        HTTPS[HTTPS / origin validation]
    end

    subgraph API process
        UV[Uvicorn]
        FACTORY[create_app factory]
        MIDDLE[Auth / body / rate limits]
        ROUTES[Document / chat / account / admin routes]
        WORKERS[Document worker threads]
    end

    subgraph External services
        SUPA[Supabase Auth]
        PG[(PostgreSQL)]
        OLL[Ollama loopback]
        QC[Qdrant Cloud]
    end

    BROWSER --> CADDY
    CLIENT --> CADDY
    TERMINAL --> UV
    CADDY --> HTTPS --> UV
    UV --> FACTORY --> MIDDLE --> ROUTES
    ROUTES --> WORKERS
    ROUTES --> SUPA
    ROUTES --> PG
    ROUTES --> OLL
    ROUTES --> QC
```

## Component responsibility

| Component | Main responsibilities | Key files |
| --- | --- | --- |
| Web UI | Library, workspace, chat, evidence, account, appearance, admin pages | `rag_training/home.html`, `workspace.html`, `admin.html`, `workspace.js`, `workspace.css` |
| HTTP API | Request validation, auth, rate/admission limits, routes, status codes | `rag_training/api.py`, `rag_training/pages.py` |
| RAG core | Parsing, chunking, embedding, retrieval, generation, validation | `pipeline.py`, `chunking.py`, `grounding.py`, `evidence.py` |
| Retrieval | BM25, dense, hybrid fusion, graph, correction, adaptive ranking | `store.py`, `search_index.py`, `graph.py`, `adaptive.py`, `corrective.py` |
| AI providers | Local ONNX embeddings, Ollama JSON, Gemini/Groq adapters | `local_ai.py`, `providers.py`, `routing.py`, `model_management.py` |
| Data access | Accounts, sessions, chats, usage, workspaces, organizations | `accounts.py`, `auth.py`, `conversations.py`, `workspaces.py`, `organizations.py` |
| Document lifecycle | Upload, catalog, versions, encryption, jobs, workers | `library.py`, `catalog.py`, `document_crypto.py`, `document_storage.py`, `job_queue.py`, `index_worker.py` |
| Operations | Monitoring, alerts, backup, restore, cloud checks | `operations.py`, `recovery.py`, `cloud_check.py`, `server.py` |

## Two independent service paths

```mermaid
flowchart LR
    Browser --> API[Authenticated API]
    API --> Scope[Workspace access]
    Scope --> Tools[Local analysis]
    Tools --> Exports[PDF, Word and Excel]
    API --> Inbox[Personal inbox]
    Inbox --> PG[(PostgreSQL)]
    PG --> Sender[Background delivery]
    Sender --> Resend[Optional Resend]
```

`productivity.py` handles extraction and numeric analysis. `productivity_export.py` uses ReportLab, python-docx and openpyxl. Attachments are generated on demand. No export service is required.

`notifications.py` handles personal preferences and delivery retries. Organization invitations use an immediate delivery path. SMTP remains available for invitations when Resend is disabled and for operator alerts. See [business email](../NOTIFICATIONS.md).

## Technology choices

| Area | Technology | Why it fits |
| --- | --- | --- |
| Language/runtime | Python 3.10+, CI on 3.13 | Package, CLI, API, AI, and test logic share one runtime |
| API | FastAPI, Starlette, Uvicorn, Pydantic | Async HTTP, typed request schemas, upload handling, OpenAPI |
| Browser | Plain HTML/CSS/JavaScript | No separate frontend build; direct integration with server-rendered pages |
| Database | PostgreSQL / Supabase | Accounts, chats, usage, organizations, RLS, migrations |
| Vector store | Embedded Qdrant or Qdrant Cloud | Local default and optional managed/remote vector storage |
| Embeddings | BGE or E5 ONNX CPU models | Pinned, checksum-verified local vectors; separate model identifiers |
| Generation | Ollama local; optional Gemini/Groq | Private default; external providers require explicit opt-in |
| Documents | pypdf, python-docx, openpyxl, python-pptx, PDFium, RapidOCR | Mixed document formats and OCR |
| Security | cryptography AES-GCM, key rings, file permissions | Document/database encryption and secret source handling |
| Deployment | Docker, Compose, Caddy, systemd, OCI VM | Reproducible container and single-host hosted deployment |
| Testing | unittest, TestClient, Playwright, disposable PostgreSQL/Qdrant | Unit, API, browser, database, vector, and recovery tests |
