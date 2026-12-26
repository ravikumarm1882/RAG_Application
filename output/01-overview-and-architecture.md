# Overview and architecture

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

Open citations to check reworded claims. Private chat explains omissions and withheld answers.

Attach files in chat or select two to six indexed documents. Compare fields and possible conflicts, then check the cited lines or pages. Uploaded files stay in the active workspace even in temporary chat.

Hybrid search can promote quoted phrases and product codes. Quick skips this step.

Private AI can choose approved local text models by task, CPU count and free memory. Super admins enable routing in Local models. Users with permission can select one model under Customize answer.

DocGems lets people search their own documents, ask questions and check the passages behind each answer. A user can retrieve text without a generation model, or request an answer composed of claims with citations. When evidence fails validation, the answer can be empty.

## From upload to evidence

1. **Choose the library.** Local development uses a directory on the machine. Invited Google users have private workspaces. Static bearer clients query a prepared index.
2. **Add sources.** In Manage my documents, select files, confirm the destination and review replacements. Check the indexing job before querying new material. Choosing an upload destination need not switch the active chat.
3. **Ask or retrieve.** Select files to narrow the question, or search the current workspace. Open cited pages to verify figures and context. A separate keyword search groups matches across the account's workspaces.
4. **Reuse the result.** Signed-in Google users can organize saved chats, branch a discussion, give feedback or export a transcript. History settings determine what is saved.

## Choose a tool

| Goal | Tool and constraints |
| --- | --- |
| Find exact wording | Retrieve matching passages. BM25 works without a query embedding on an existing index. |
| Explain a policy | Ask for a cited answer. Compare each claim to its quoted source. |
| Compare contracts | Select two to six files for comparison. Other text tools accept one to six. |
| Study a document | Generate a summary, facts, FAQs, quizzes, flashcards or translated excerpts. Results can be saved as JSON. |
| Inspect a chart | Try table extraction for native data. Visual interpretation requires one image or one PDF page and a local vision model. |

The API reuses up to six PostgreSQL connections per worker by default. See PERFORMANCE.md for tuning and benchmarks. Private AI shares one generation slot. per server process by default. Text and vision calls wait up to two seconds for capacity. See INFERENCE.md for deployment settings and timing metrics.

> **Reading the guides.** These guides cover DocGems through v1.20.6. Share files in Organizations. Sign out from the header. Admins can export audit events. See Local models in the admin portal for service health and approvals. Open Appearance for themes, text scaling, motion, contrast and keyboard help. Workspace answer defaults override your profile. Choose Matching passages and press Send to search. Unverified answers may include separate excerpts. Use numbered citations to review exact source excerpts. Open Preferences and expand the user guide for help with each choice. Guide 02 explains the data model, 03 covers installation, 04 covers Google accounts and 05 covers verification.

---

## Review a document without a model call

In **Documents**, select up to six indexed files from one workspace. Choose **Document intelligence → Citation-backed report**. Use a focus phrase such as renewal, run the tool and expand **Found in** to check dates and exceptions. Download Word for editing, Excel for review or PDF for sharing. Keep exported copies private.

| Goal | Tool | What to verify |
| --- | --- | --- |
| Read a long document | Executive or detailed summary | Open the original excerpts in context. |
| Track obligations | Structured fields and timeline | Check units, explicit dates and missing entries. |
| Clean a library | Classify, tag and find duplicates | Review overlap before deleting a file. Manual labels override automatic tags. |
| Compare numeric trends | Analyze tables and chart series | Check skipped rows, currency and the order of observations. |

See [document productivity](../DOCUMENT_PRODUCTIVITY.md) and the [visual index](06-visual-index.md). Hosted users can review processing outcomes in **Account → Notifications**. Open **Documents** for job progress and retries.

## Request and storage paths

```text
Browser: home.html or admin.html         rag-training CLI
           | HTTPS / JSON or upload             |
           v                                    |
   FastAPI factory + middleware                 |
       |              |                         |
       |              +--> RAGPipeline <--------+
       |                    |        |
       |                    |        +--> Provider policy
       |                    |             Local ONNX / Ollama
       |                    |             Optional Gemini / Groq
       |                    v
       |              Files + Qdrant vectors
       |
       +--> Supabase Auth --> Google identity
       +--> psycopg -------> PostgreSQL schema docgems
```

**Read the branches by access mode.** Development can use the application without Supabase. The CLI calls Python services directly. In Google mode, the browser presents a DocGems cookie to FastAPI. The server validates the session and resolves a workspace before opening its index. PostgreSQL holds account and chat records. File bytes and vectors live on the application host.

### Inside an answer request

- `POST /v1/retrieve` returns ranked source passages. `POST /v1/ask` also invokes the generator. `POST /v1/chats/send` coordinates a Google user's saved conversation.
- The pipeline applies source restrictions, retrieves candidates, optionally follows indexed links and validates generated claims. The browser renders the returned evidence. It does not call the vector store directly.
- Private mode uses BGE or E5 on CPU and local Ollama. Hybrid keeps embeddings local but sends generation inputs to Groq. Cloud uses Gemini embeddings and Groq generation. Image interpretation uses local Ollama in all three modes.

> **Deployment boundary.** The API can run indexing workers or share its volume with dedicated workers. Each workspace uses embedded or opt-in Qdrant Cloud storage. Keeping only PostgreSQL backups will omit documents, workspace metadata and indexes. The Windows launcher manages local processes and does not provision hosting.

---

## Code and dependency map

Paths in this suite are relative to the repository root. Python module names in the table refer to `rag_training/`.

| Layer | Implementation and role |
| --- | --- |
| Web UI | `home.html` and `admin.html` combine HTML, CSS variables, responsive styles and JavaScript. DOM state, tab storage and browser requests replace a separate frontend build. `dashboard.html` is a report template. |
| HTTP | `api.py` creates FastAPI routes. Uvicorn serves ASGI. Pydantic constrains request fields, Starlette handles uploads and worker dispatch, and python-multipart parses forms. |
| Identity | `google_login.py`, `auth.py` and `accounts.py` separate Supabase Auth PKCE, local password sessions and PostgreSQL operations. `admin.py`, `privacy.py` and `usage.py` enforce account controls. |
| Library | `library.py`, `catalog.py` and `workspaces.py` coordinate jobs, versions and directories. pypdf reads text, PDFium renders pages, pdfplumber reads ruled tables, Pillow and RapidOCR handle images. |
| Office files | `formats.py` and `pipeline.py` use openpyxl, python-pptx and python-docx. defusedxml supports safer XML processing. `intelligence.py` handles analysis tasks. |
| Search | `chunking.py`, `store.py`, `ranking.py`, `graph.py` and `grounding.py` connect qdrant-client, lexical ranking and evidence checks. portalocker coordinates index access. |
| Inference | `local_ai.py` uses tokenizers and ONNX Runtime for local vectors. `providers.py` builds cloud HTTPS requests. `runtime.py` manages deadlines and trace events. |
| Operations | `scripts/` holds setup, launcher, evaluation and release helpers. `migrations/` contains ordered SQL. `tests/`, `datasets/`, `quality/` and `.github/workflows/` implement checks. |

**Repository conventions.** `docs/` is sample input. `output/` contains documentation. `.rag/` holds local state and models. `pyproject.toml` declares extras, the console entry point and packaged HTML. `requirements.txt` pins the base dependencies.
