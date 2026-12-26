# DocGems

[Browse all 13 guides and diagrams](output/06-visual-index.md)

**v1.20.0–5** [Document productivity](DOCUMENT_PRODUCTIVITY.md) adds focused summaries, timelines, structured fields, automatic labels, overlap detection, numeric charts, PDF and Office exports and cited reports. Refresh the API extra for ReportLab or rebuild the container.

**v1.19.13** [Business email and notifications](NOTIFICATIONS.md) adds the personal inbox, notification preferences and optional Resend delivery. Apply migration 017 after 016.

**v1.19.12.1–5** [Document storage and indexing](DOCUMENT_OPERATIONS.md) covers OCI replicas, migration 016, queue configuration, upload recovery and offline lifecycle policies. These features are opt-in.

**v1.19.12** [Monitoring, alerts and recovery](OPERATIONS.md) covers the super admin dashboard, offline backup schedule and isolated restore.

[Windows Docker test lab](DOCKER_LAB.md) runs isolated integration checks with disposable PostgreSQL and Qdrant.

**v1.19.11** Follow the [Oracle staging runbook](ORACLE_STAGING.md) for deployment, two-account validation and restart testing.

**v1.19.10.1** Run `python -m rag_training.cloud_check --database --vectors` for your [active deployment profile](CLOUD_READINESS.md#choose-the-readiness-profile).

**v1.19.10** [Qdrant Cloud is optional](QDRANT_CLOUD.md). Embedded storage remains the default. Verify isolation, migration, deletion and rollback with synthetic data before rollout.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

See [single-host cloud readiness](CLOUD_READINESS.md) for the v1.19.9 preflight, Linux deployment templates and recovery checks.

v1.19.8 adds [Organizations](ORGANIZATIONS.md) for Supabase accounts. Apply migration 014 after 012, restart and verify shared access, invitation expiry and member removal before rollout.

**Upgrading to v1.19.7.** Refresh the API dependencies with `python -m pip install -e ".[api]"` in the application environment. Fully close and reopen the launcher after upgrading. See [performance, pooling and optional indexes](PERFORMANCE.md).

Open **Dashboard** to switch workspaces, **Documents** to select indexed files or **AI Chat** to ask questions. See the [workspace guide, route map and screenshots](SAAS_REDESIGN.md).

## Private AI inference controls (v1.19.5)

If DocGems is busy, wait a moment and retry. Operators can [configure local inference](INFERENCE.md) to balance response time and memory usage.

## Answer verification (v1.19.4)

Private AI explains why an answer was withheld or some claims were omitted. Open citations to check reworded claims and conditions. See [how verification works](ANSWER_VERIFICATION.md).

## Compare documents (v1.19.3)

Use **Attach files** in chat or select two to six indexed files. Open **Compare documents** to check fields and possible conflicts with source references. Uploads persist in the active workspace, including in temporary chat. See [comparison and version review](MULTI_DOCUMENT.md).

## Advanced retrieval (v1.19.2)

In Private AI, choose **Hybrid** to prioritize quoted phrases and identifiers such as `PX-410`. Automatic already uses Hybrid for answers. Quick skips the extra ranking. See [examples and recall measurements](ADVANCED_RETRIEVAL.md).

[Changelog](CHANGELOG.md) · [Release process](RELEASING.md)

DocGems answers questions about Markdown, TXT, CSV, PDF, DOCX, XLSX, PPTX, PNG, JPEG and WebP files. DocGems defaults to local CPU embeddings, embedded Qdrant and Ollama. The browser, API and CLI use the same AI policy. No Gemini or Groq key is required for private mode.

## Finding passages in chat (v1.19.1.1)

Choose **Matching passages** and press **Send** to inspect sources. **Regenerate** always requests an answer. When Private AI cannot verify an answer, it can show up to three matching excerpts with their sources. See [answer modes](ANSWER_MODES.md).

## Intelligent local model routing (v1.19.1)

Super admins can enable [automatic local routing](MODEL_ROUTING.md) under **Local models**. DocGems selects approved text models by task, available memory and CPU capacity. When permitted, use **Customize answer** to select a model for one question. Fixed generation remains the default.

## Account navigation and sign-out (v1.19.0.1)

**Supabase upgrade required.** Back up PostgreSQL, stop workers and apply [012_session_audit.sql](migrations/012_session_audit.sql) after 011 as the migration owner. Password deployments need a writable private .rag directory. IP recording defaults to off. Review [audit retention, alerts and exports](SIGN_IN_AUDIT.md) before rollout.

Use **Sign out** in the workspace or admin header. Open your initials for **Sign out on all devices**, session help and links available to your role. Read the [session guide](SESSION_MANAGEMENT.md) for keyboard navigation and expiry behavior.

## Local model management (v1.19.0)

On Private AI with Supabase sign-in, open **Admin portal > Local models** to check Ollama connectivity and installed models. Super admins can test and approve local models and select server defaults. Changing embeddings requires restart and reindexing. See [Local models](LOCAL_MODELS.md).

## Workspace answer defaults (v1.18.4)

Sign in to Private AI and open **Workspace answer defaults**. Choose which search, answer and writing settings to inherit from your profile. See [workspace preferences](WORKSPACE_PREFERENCES.md) for examples and upgrade notes.

## Appearance and accessibility (v1.18.3)

Open **Appearance** to preview themes, text size, contrast, motion and chat spacing. Use **Temporary chat** for an unsaved thread. See the [keyboard guide and storage options](ACCESSIBILITY.md).

## Advanced answer customization (v1.18.2)

Select **Answer with citations → Customize answer** to change the presentation for one question. Choose steps or a table, pick an audience, expand numbered sources, copy results or retry a previous question. See the [customization guide](ANSWER_CUSTOMIZATION.md) for examples, evidence checks and language limitations. Restart the application after upgrading from v1.18.1. No additional migration, model, key or reindex is required.

## Private AI answer modes (v1.18.1)

Choose **Answer with citations** in chat and select **Quick**, **Balanced** or **Deep Research** for the next question. Save a default under **My profile → Private AI preferences**. Balanced is the starting choice. Deep Research compares indexed evidence locally and can abstain if a claim fails validation. See the [answer mode guide](ANSWER_MODES.md) and [local measurements](LATENCY.md).

Restart after upgrading from v1.18.0. Existing preferences and indexes remain compatible. No new migration, model download, API key or environment change is required.

## Personalize Private AI (v1.18.0)

In a signed-in Private AI account, open **My profile → Private AI preferences**. Choose how to search, request a writing style and language, adjust the chat reader or use temporary replies. Each setting has inline help. Open **User guide** in the panel or read the [full preferences guide](USER_PREFERENCES.md).

**Supabase upgrade required.** Back up PostgreSQL, stop API workers and apply [011_user_preferences.sql](migrations/011_user_preferences.sql) after 010 as the migration owner. Restart with the new code. See [account configuration](ACCOUNTS.md#private-ai-preferences) for encryption, defaults and verification. No new environment variables or reindex are required.

## Retrieval performance (v1.17.6)

Restart the application after upgrading. No database migration or new credentials are required. Existing indexes remain readable. Rebuilding an older index enables automatic vector and keyword caching for up to 5,000 chunks. File filters remain exact. Local Ollama responses are validated before display.

See [latency measurements and setup](LATENCY.md) for the optional FAISS index and experimental extractive answers. Both are off by default because they can affect accuracy.

## Windows launcher

The launcher checks service health every 15 seconds. **Restart API** restarts its own server while leaving Ollama running. Save unfinished work first. For changed code or environment settings, close the launcher and start it again.

After the [initial setup](ACCOUNTS.md), double-click **Start DocGems.cmd** in the project folder. Keep the launcher minimized while working. No separate PowerShell terminals are needed.

The launcher uses the project virtual environment, local Ollama and HTTPS on the configured `DOCGEMS_ORIGIN` (default `https://localhost:8000`). It expects `.rag/certs/localhost.pem` and `.rag/certs/localhost-key.pem`, a trusted browser certificate and an installed Ollama model. It checks Ollama, starts missing services and opens your browser after the HTTPS health check succeeds. Sign-in and model inference are separate from this check.

- **Open browser** reopens DocGems. A second launch points you to the existing window.
- **Stop both** stops DocGems and Ollama. If the project's portable Ollama was already running, confirm before interrupting other apps. Stop independently installed Ollama from its own controls.
- **Close launcher** stops only services started by this window. A pre-existing DocGems server stays under its original terminal's control.

If startup fails, check the message and `.rag/launcher.log`. This launcher is for local Windows use. For manual startup see the [account guide](ACCOUNTS.md).

## Google accounts, workspaces and chat (v1.17.5)

**Upgrading to v1.17.5.** Stop the Supabase API worker and back up PostgreSQL before running [010_privacy_administration.sql](migrations/010_privacy_administration.sql) after 009 as migration owner. This permanently replaces historical audit actor and target IDs with random aliases. Keep RLS enabled. Restart and open **Admin portal → Privacy** as a super admin to monitor retention and retry pending cleanup. See the [operator guide](ACCOUNTS.md#privacy-administration-in-v1175). Existing encryption keys stay unchanged.

**Upgrading to v1.17.4.** Supabase installations require [009_database_encryption.sql](migrations/009_database_encryption.sql) after 008, even if encryption is disabled. Applying the SQL leaves existing data unchanged. To protect saved chats, profile names, email addresses and device labels, stop the server, back up PostgreSQL and follow the [database encryption procedure](ACCOUNTS.md#database-encryption-in-v1174). Use a dedicated `DOCGEMS_DATABASE_KEYS` secret. Local mode needs no SQL change.

**Upgrading to v1.17.3.** Reinstall your existing extras to pick up the cryptography dependency. No SQL change or reindex is required. Document encryption is opt-in. Stop the API, back up the libraries and follow the [migration and key rotation guide](ACCOUNTS.md#document-encryption-in-v1173) before enabling `DOCGEMS_DOCUMENT_KEYS`. This protects managed originals and saved versions. Indexes can still contain readable passages.

**Upgrading to v1.17.2.** Stop the Supabase API worker, apply [008_account_deletion.sql](migrations/008_account_deletion.sql) after 007 as migration owner, reinstall the current extras and restart. Sign-in requires this migration. Set `SUPABASE_SECRET_KEY` on the server to enable [account deletion](ACCOUNTS.md#account-deletion-in-v1172). Keep the publishable key for login. Local mode needs no change.

**Changes in v1.17.1.** Reinstall the current package extras and restart the API. No database migration or index rebuild is needed. Check existing retention rules before restart because overdue chats are eligible for startup cleanup. New Google profiles default to 90 inactive days. Existing settings are preserved. Set `DEFAULT_CHAT_RETENTION_DAYS=0` for indefinite retention on new profiles.

Open **My profile → Privacy and security** to choose a preset, preview how many saved chats would be deleted across all workspaces and confirm a shorter period. The chat list shows expiry dates and seven-day reminders. See [chat retention](ACCOUNTS.md#chat-retention-in-v1171).

Follow the [Google and PostgreSQL setup guide](ACCOUNTS.md) to enable invitation-only Google sign-in, profile editing and administrative APIs. Existing development, API key and password configurations remain available. After Google sign-in, select **Upload Your First Doc** or **Manage my documents**. Each private workspace has a separate document folder, Qdrant index, chat history and background job. You can delete the last personal file. Chat becomes available again after the next successful upload.

**Upgrading from v1.16** — Reinstall the package with the existing extras and restart the API. In a private Windows environment run `.\.venv\Scripts\python.exe -m pip install -e ".[api,local]"`. No SQL migration is required. Existing v1.16 documents remain searchable. Index newly supported formats and reindex older files if the analysis tool reports a missing or stale fingerprint. See [Document intelligence](#document-intelligence).

**Upgrading from v1.15** — For Supabase, stop the server and run [007_workspaces.sql](migrations/007_workspaces.sql) after 006. Reinstall the existing package extras and restart. Your current documents, index and conversations stay in Default. No reindexing is required for the upgrade. See the [workspace guide](ACCOUNTS.md#knowledge-bases-and-workspaces).

Use **Knowledge bases → New workspace** to separate collections. Customize instructions, passage size and search depth for each. At upload time, choose or create a destination workspace and confirm any replacements without changing the active chat. **Search across workspaces** groups keyword matches across your own indexes. Ordinary chat stays in the selected workspace. Account quotas are shared. Portable workspace ZIPs include current files and settings and are unencrypted.

**Upgrading from v1.8** — Apply [the conversation migration](migrations/002_conversations.sql) as the database owner before restarting. See the [account guide](ACCOUNTS.md) for details. Google users can create, reopen, rename and delete chats. The configured PostgreSQL database retains questions, replies and source excerpts even under local AI settings. Removing a file leaves saved chats intact.

**Upgrading from v1.9** — Apply [003_usage.sql](migrations/003_usage.sql) as the migration owner before deploying. See [usage configuration](ACCOUNTS.md#usage-and-plans) for limits, reset times and premium assignments. Open **My profile → My usage** to check your allowance.

**Upgrading from v1.10** — Run [004_admin.sql](migrations/004_admin.sql) as migration owner before restarting. Admins and super admins can open the [admin portal](ACCOUNTS.md#admin-portal) at /admin to manage registered accounts, monitor usage and review audit records.

**Upgrading from v1.11** — Run [005_privacy.sql](migrations/005_privacy.sql) as migration owner, update the API dependencies and restart. See [Privacy and security](ACCOUNTS.md#privacy-and-security) for encrypted exports, session controls, chat retention and the scope of account deletion.

**Upgrading from v1.12** — Install the updated dependencies with `python -m pip install -e ".[api,local]"` and restart. No database migration is needed. Reindex existing libraries to enable OCR and source fingerprints for new citations. See [document management](ACCOUNTS.md#advanced-document-management).

**Upgrading from v1.13** — For Supabase, apply [006_chat.sql](migrations/006_chat.sql) after the privacy migration. In the project environment run `python -m pip install -e ".[api,local]"` for private or hybrid mode, or use `.[api]` for cloud mode. Restart the API. Existing indexes and documents need no changes.

Open **Chat with my docs** to search, pin or archive conversations. Use **Branch here** to keep an independent copy through a reply. Edit and resend questions, regenerate replies, save personal answer edits, rate answers and export saved conversations. See the [advanced chat guide](ACCOUNTS.md#advanced-chat-in-v1140) for follow-ups, cancellation, quotas and privacy.

**Upgrading from v1.14** — Reinstall the editable package with your existing extras and restart the API. No migration, model download or index rebuild is required. Review [automatic retrieval](#automatic-retrieval-and-evidence-confidence) and [offline evaluation results](EVALUATION.md#phase-15-automatic-retrieval).

## Private setup

Use Python 3.10 or newer. Run these commands from the project root. Copy the sample environment only on a fresh checkout.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[api,local]"
python -m rag_training.install_model bge-small-en-v1.5
```

Install [Ollama](https://ollama.com/download) or extract its portable Windows build to `.rag/ollama`. Start the service with `.\Start-DocGemsOllama.ps1` in a separate terminal. It binds loopback, disables cloud features and uses one parallel generation. If using an existing service, set [OLLAMA_NO_CLOUD=1](https://docs.ollama.com/faq) in the service environment and restart it first. App .env variables do not configure a separately running service.

```powershell
# In your activated application terminal
if (Test-Path .rag/ollama/ollama.exe) { .\.rag\ollama\ollama.exe pull qwen2.5:3b } else { ollama pull qwen2.5:3b }
rag-training index docs
rag-training ask "How much does the Starter Plan cost?"
```

Downloads require network access during setup. Inference uses pinned, checksum-verified ONNX files and Ollama's [structured JSON output](https://docs.ollama.com/capabilities/structured-outputs). Without Ollama, matching passages still works on an existing index. For an alternate CPU encoder, install `python -m rag_training.install_model e5-small-v2`, set `LOCAL_EMBEDDING_MODEL=e5-small-v2`, restart and index again. BGE and E5 use different query prefixes and pooling. Long inputs are encoded in multiple token windows.

## Ollama deployment decisions for v1.6.0

Keep `OLLAMA_BASE_URL=http://127.0.0.1:11434` when FastAPI and Ollama share a network namespace, including a single-host production deployment. The client accepts only loopback HTTP and does not follow redirects. Keep the service off the public internet.

| Future topology | Example endpoint | Required before use |
|---|---|---|
| Separate containers | `http://ollama:11434` | Explicitly authorize the service on an isolated Docker network. |
| Dedicated GPU host | `http://10.0.1.20:11434` | Restrict access to the application and protect traffic in transit. |
| Internal gateway | `https://ollama.internal.example.com` | Add authenticated HTTPS with certificate verification. |

These three examples require backend changes. Changing the environment variable alone will fail validation. Review allowed destinations, transport security, and document privacy before enabling any remote inference. Keep cloud fallback disabled.

## Processing modes

| PRIVACY_MODE | Embedding | Generation, verification, planning and review |
|---|---|---|
| private (default) | Local BGE or E5 | Local Ollama |
| hybrid | Local BGE or E5 | Groq |
| cloud | Gemini | Groq |

External modes require `ALLOW_EXTERNAL_AI=true` plus `GROQ_API_KEY` and, for cloud, `GEMINI_API_KEY`. Cloud embedding sends passage text, titles and search queries to Gemini. Groq receives prompts, selected passages and metadata as required by the enabled features. Automatic cloud fallback is disabled. The hybrid search algorithm is independent of the privacy mode. Restart the server after configuration changes. Shell variables override .env. Keep API keys on the server.

Private mode controls the built-in model calls. It does not encrypt local files, isolate OS users or restrict third-party Python extensions. Use a trusted host. Optional reranking and context tokenizers may need separate model downloads. Keep private documents outside Git.

Each local encoder has a separate default index under `.rag/qdrant-<model>`. The previous Gemini index stays at `.rag/qdrant`. Run **Reindex folder** or the CLI index command once after switching models. For explicit index paths and tenant directories, choose a separate path or back up before rebuilding. Reindexing an explicit path replaces that index.

From the project root you can also run `python -m rag_training` with the same arguments. Replace `docs` with your document folder. Run `index` again after editing the documents. The local database stores source text, relative filenames, line ranges, and vectors. Hidden paths and symbolic links are skipped.

## Tracing and provider resilience

```powershell
rag-training evaluate --mode bm25 --trace
rag-training ask "When are invoices due?" --trace --deadline 45 --json
```

Use `--trace` with `ask`, `evaluate` or `index`, or construct `RAGPipeline(trace=True, deadline=45)`. Each query has a trace ID shared across its stages. JSON events go to stderr and normal results stay on stdout. Events include elapsed milliseconds, candidate and claim counts, cache hits, provider token totals when available, retries and fallback reasons. They omit questions, filenames, passage text, answers, credentials and raw errors. Other diagnostics may also appear on stderr.

The default query budget is 90 seconds per question. A provider request has up to 60 seconds across at most three attempts. The pipeline checks remaining time at stage boundaries and caps socket timeouts and retry waits. Deadlines are cooperative. An in-progress local model, custom function or blocking read can finish late. Indexing uses a separate provider budget for each passage.

Transient HTTP failures can trigger retries with jittered exponential backoff and Retry-After handling. Gemini transport failures can also retry. Groq transport timeouts skip replay because the first generation may already have completed. Retried requests may consume additional quota. After three consecutive exhausted transient calls, the pipeline pauses that provider for 30 seconds before allowing one recovery probe. Each provider has its own in-memory circuit for the lifetime of the pipeline. The default retrieval mode can still use BM25 during a Gemini outage.

## Local REST API

From the project root in PowerShell, start the default development server. No application key or browser login is required for a fresh local setup.

```powershell
python -m pip install -e ".[api]"
python -m uvicorn rag_training.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Open the [home page](http://127.0.0.1:8000/), select **Chat with my docs** and enter a question. Matching passages uses local BM25. Answer with citations uses the selected generation provider. Private answers combine local semantic and keyword search. Choosing a starter fills the question field and selects cited answers. Sending an unchanged starter uses hybrid search and the selected generator. The examples are static. Provider keys stay on the backend.

Development mode accepts loopback requests only. Other software and users on this computer can read the development index and trigger provider calls. Use this mode only on a trusted computer. Do not proxy it or expose it to a network. For an explicit local configuration set `APP_ENV=development` and `AUTH_ENABLED=false` with no application credentials. If you previously set a temporary key, run `Remove-Item Env:RAG_API_KEY -ErrorAction SilentlyContinue` in your shell before launching.

Try [the API docs](http://127.0.0.1:8000/docs) or use PowerShell in a second terminal.

```powershell
$body = @{ question = "How much unused PTO rolls over?"; mode = "bm25" } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8000/v1/retrieve -Method Post -ContentType application/json -Body $body
```

| Endpoint | Access | Result |
|---|---|---|
| GET / | Public | Home page and interactive sample questions |
| GET /health | Public | Process liveness |
| GET /ready | Selected access mode | Checks the caller's local index, independent of provider availability |
| POST /v1/retrieve | Selected access mode | Ranked passages with citation IDs, text and locations |
| POST /v1/ask | Selected access mode | Validated claims and citations or insufficient evidence |
| POST /auth/login and /auth/logout | Production HTTPS | Start or revoke a browser session |
| GET /docs, /openapi.json | Public | Interactive documentation and schema |

The two query endpoints accept a nonblank question up to 2,000 characters and an optional mode (`fallback`, `dense`, `hybrid`, `bm25`). Use JSON with Content-Length up to 32 KiB. The service permits 60 requests per index per rolling minute, four active operations and eight queued for up to 500 ms.

### Authenticated access

Set these variables in the server environment or the ignored `.env` file. Restart after changes. Existing `RAG_API_KEY` or `RAG_TENANTS` settings preserve authenticated API access. Combining them with `AUTH_ENABLED=false` stops startup. Explicit Python key-to-pipeline mappings always require authentication.

- **API clients** use `APP_ENV=api` and one key configuration described below. Send `Authorization: Bearer <key>`. The browser shows a key input in this mode only.
- **Production** uses `APP_ENV=production`, a key configuration for API clients, and `RAG_USERS` for browser accounts. Keep `AUTH_ENABLED` true or unset. Serve HTTPS using a valid TLS certificate and key, for example with Uvicorn's `--ssl-certfile` and `--ssl-keyfile`. Plain HTTP is rejected.

Generate a separate random API key with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Run `python -m rag_training.auth` to create a salted password hash interactively. For a single index, replace both placeholders below. For multiple indexes replace `default` with the corresponding tenant name.

```dotenv
APP_ENV=production
RAG_API_KEY=<random-key>
RAG_USERS='{"alex":{"tenant":"default","password_hash":"<generated-hash>"}}'
```

Production users sign in through **Chat with my docs**. Sessions use a Secure, HttpOnly, SameSite=Strict cookie, expire after one hour, and are revoked by **Sign out** or server restart. Sign-in attempts are limited to 10 per minute per client address. The account registry is static and the session store is process-local. Use one worker.

### Separate tenant indexes

Use either `RAG_API_KEY` for the default index or `RAG_TENANTS` for isolated indexes. The latter is a JSON object mapping lowercase tenant names to distinct random bearer keys of 32–256 printable non-space ASCII characters. Store it in the server environment. For example, a tenant named `alpha` reads only `.rag/tenants/alpha`. Prepare that index with `rag-training index ./alpha-docs --index-path .rag/tenants/alpha`. Restart after key changes. An authenticated key can read all passages in its assigned index.

Keep this service on loopback for local use. Embedded Qdrant and process-local limits require one worker. Before external deployment, provide TLS termination, shared access controls and shared throttling appropriate to the deployment. To run API tests install `python -m pip install -e ".[api,test]"` and run `python -m unittest discover -s tests`.

## Document intelligence

Open the active workspace’s document library. **Quick summary** selects up to two representative sentences locally from the beginning of each indexed file. Choose **Analyze** beside one file or check up to six files and expand **Document intelligence**. Pick a tool and an output language where available, then select **Run tool**. The [local productivity tools](DOCUMENT_PRODUCTIVITY.md) operate on the server without a model call, retain source wording and support file downloads.

| Tool | What to expect |
| --- | --- |
| Summarize, compare, extract key facts | Short labeled findings with original quotes. Compare needs at least two files and citations covering all selected files. |
| FAQs, practice quiz, flashcards | Expand an answer or flip a card to review its sources. Quiz drafts are for self-assessment and stay in the browser. |
| Translate excerpts | Select a target language. Quotes remain in the source language. Language quality depends on the configured model. |
| Extract tables and chart data | Local row extraction from CSV, visible Excel sheets, Word tables, PowerPoint tables and category charts, and ruled PDF tables. |
| Interpret an image or chart | Choose one image or one PDF page. Set `OLLAMA_VISION_MODEL` to an installed local image-capable model and restart the API. Verify the interpretation against the original. |

**Coverage.** Quick summaries consider up to 200 sentence fragments and show up to 360 characters. Generated text tools share up to 12,000 indexed characters across the selection and return up to six items. Longer inputs use sampled passages and show the number of characters used. Review citations for context. Table output stops at 30 tables, 500 rows per table or 100,000 characters including cell overhead. Truncated output is marked. Download results as JSON before changing the selection.

**Local visual interpretation on Windows.** With the bundled Ollama server running, run `.\.rag\ollama\ollama.exe pull qwen3-vl:2b`. Set `OLLAMA_VISION_MODEL=qwen3-vl:2b` in `.env` and restart the DocGems API. Keep your existing `OLLAMA_MODEL` for text. To check both PNG and PDF analysis with a generated chart, run `.\.venv\Scripts\python.exe scripts/check_vision.py` with the API and test dependencies installed.

DocGems sends the selected image or page to local Ollama. For Qwen3-VL 2B it limits the longest side to 448 pixels to reduce CPU time. OCR and previews keep their usual resolution. Crop small labels into a separate image if needed and verify numbers against the original.

**Verify visual interpretation.** The [local check](scripts/check_vision.py) uses a temporary library and calls the analysis API with a generated PNG and page 2 of a PDF. Both should report March with 100 orders and April with 200. The first request can take over a minute on CPU. If the tool reports no configured model, check `OLLAMA_VISION_MODEL` and restart the API. If the provider is unavailable, confirm Ollama is running and that `.\.rag\ollama\ollama.exe list` shows the configured model on the API host.

**File handling.** Excel reads cached cell values from visible sheets, with a 500,000-cell budget. Save a recalculated workbook if formula results are missing. PowerPoint reads slide text, native tables and supported category-chart values. Legacy XLS and PPT files require conversion. Office archives are limited to 64 MiB expanded. PNG, JPEG and WebP images up to 25 megapixels use local OCR. Recognition varies by script and image quality. Scanned tables and embedded pictures may need a separate image or PDF page for visual interpretation.

**Privacy.** Local summaries and table extraction use no generation provider. Private text tools use Ollama. Hybrid and cloud text tools send selected excerpts, filenames, language and workspace preferences to Groq. Visual interpretation uses local Ollama in every mode. The normal embedding policy applies to OCR text and extracted content. Review development folders before reindexing because they may contain images and spreadsheets that were previously ignored. See [account limits and API](ACCOUNTS.md#document-intelligence-in-v1170).

## Manage documents in the browser

Start the local development server and open **Manage documents**. Use **Reindex folder** to index existing files or **Upload and index** to upload one or more files. Uploading the same name replaces a file after confirmation. **Delete** removes a source file from disk. Keep at least one readable file. Each change indexes the entire folder incrementally and replaces the default index. The panel shows the last publication time, file and chunk counts, and embedding reuse.

Set these positive integer limits in `.env` and restart the server. The browser reads the active limits from the server. Sizes use MiB (1,048,576 bytes).

```dotenv
MAX_FILE_SIZE_MB=50
MAX_UPLOAD_SIZE_MB=200
MAX_UPLOAD_FILES=50
```

The browser streams multipart uploads and shows the percentage transferred. The server spools large files to disk and stages them in the source folder. Allow temporary disk space for two copies of a batch plus the replacement database. Text extraction, chunks and vectors still use memory. Large inputs may take many embedding calls.

Upload, delete and reindex requests start one background job at a time. Chat continues using the published index while the next one builds. The first index must finish before search is available. The progress estimate weights file reading at 10%, passage processing at 85% and publication at 5%. Reopen **Manage documents** to resume monitoring. Job status lives in the server process. Use one server worker and let jobs finish before restarting.

The default folder is `docs` in your working directory. Files there may appear in Git. For private files, set `RAG_DOCS_DIR=.rag/private-docs` in your local `.env` before starting the server. Use the same folder for CLI indexing. Only use trusted documents. The selected embedding model receives new or changed passages. PDF pages without selectable text use local OCR with the API extra installed. Word support covers DOCX body paragraphs and tables. Reindex existing PDFs to enable page citations. CSV files are indexed as UTF-8 text. Other citations use extracted line numbers. Set PDF_OCR=false to skip OCR on new pages.

Select **Auto-index folder changes while open** to check for external changes every ten seconds using filenames, sizes and modification times. Close the panel to stop watching. After a failure, correct the problem and reindex before enabling the watcher again. Avoid concurrent CLI or disk edits during indexing. The browser can restore files after an indexing error, but it does not provide backups against crashes or intentional deletions.

The folder and watcher settings above apply to loopback development. Other local processes can modify files in this folder. Supabase mode uses account-specific storage and the same upload limits. API key and production modes keep their existing query-only access.

## Incremental indexing and query caches

```powershell
rag-training index docs
rag-training index docs --rebuild
```

The first command rescans the folder and reuses stored vectors for matching model, relative filename, section path and text. Unchanged runs leave the active index intact. Changes publish a complete replacement with refreshed line numbers and removed passages omitted. An empty source folder raises an error and preserves the previous index. Use the second command to ignore saved vectors and re-embed all distinct inputs.

In Python, `rag.index("docs")` returns the passage count. Inspect `rag.last_index_stats` for `embedded`, `reused` and `unchanged`. Use `rag.index("docs", rebuild=True)` after changing embedding behavior under the same model name.

Each pipeline holds up to 128 query embeddings and 128 candidate lists in memory. Repeated requests in the same process can reuse them. A new index generation invalidates both. Generated answers and transient embedding failures are never cached. Use `RAGPipeline(cache_size=0)` to disable in-memory caching. CLI evaluation disables these caches for comparable timings.

If you have a JSON index from the previous version, run `rag-training migrate-index` after installing the updated dependencies. It imports `.rag/index.json` into an empty Qdrant store without calling either API. You can also pass a different JSON file as an argument.

By default, `ask` prints each distinct source quote with its citation ID, filename, and the quote line range when uniquely located, otherwise the passage range. Use `--json` to include the generated claims and their citations. The CLI drops claims with missing or invalid citations and reports insufficient evidence when no claim survives. The displayed quote lets you judge whether it supports the claim.

If query embedding fails or vector search returns no passages, BM25 scans the existing Qdrant passage text for matching words. No rebuild is needed. This scan is intended for small collections. If no words match, the pipeline skips Groq and returns no claims. Indexing still requires embeddings.

By default Qdrant runs in the Python process with no server or database account. Its embedded mode is intended for small local collections and supports one process accessing the store at a time.

## Use from Python

```python
from dotenv import load_dotenv
from rag_training import RAGPipeline

load_dotenv()
rag = RAGPipeline(index_path=".rag/qdrant", top_k=6)
rag.index("docs")  # Run once per document update.
claims = rag.ask("How much does the Starter Plan cost?")
for claim in claims:
    print(claim["text"], claim["citations"])
```

By default, `rag.retrieve(question)` returns passages with IDs and source locations without generating an answer. `rag.ask(question)` returns validated claims and their citations, or an empty list when none pass validation. The CLI loads `.env` automatically. Applications importing the package can set environment variables or load their own `.env` file.

## Automatic retrieval and evidence confidence

DocGems-created API pipelines use `auto` for searches and answers. Python and CLI callers opt in with `RAGPipeline(strategy="auto")` or `--strategy auto`. Injected pipelines keep their own settings.

1. Search normally using the requested retrieval mode. When the question names one matching linked document, follow up to two unambiguous links within the index. Use the path only if it adds a missing question term. File selection disables link expansion.
2. Check question terms against the passages before generation and the cited quotes afterward. A linked answer needs citations for every passage on the path. Auto checks digit-based amounts, clipped words and numbers, basic negations and conflicting amounts on otherwise identical lines. No extra planning or verification model call is required. Explicit `--verify semantic` adds the model check. Use corrective retrieval separately.
3. Review the confidence label alongside the sources. `direct` means every claim matches a whole cited excerpt after case and final-period normalization. `partial` means at least one claim differs. Both describe wording overlap. Neither estimates the probability of correctness. Unique excerpts can have `quote_start` and `quote_end` in addition to the original passage bounds.

These English-oriented checks can miss paraphrases or accept a related passage about a different subject. Include the subject and requested fact in the question. Use Matching passages to inspect sources when an answer is withheld.

## Graph and agent retrieval

The CLI and Python default strategy is `standard`. Use `--strategy graph` for explicit relationships between indexed documents. A [sample project](datasets/linked/docs/atlas.md) links to a plan which references a support tier. Its answer requires three sources. Use a separate index for this example.

```powershell
rag-training index datasets/linked/docs --index-path .rag/linked
rag-training evaluate --index-path .rag/linked --dataset datasets/linked/questions.jsonl --mode bm25 --k 3
rag-training evaluate --index-path .rag/linked --dataset datasets/linked/questions.jsonl --mode bm25 --k 3 --strategy graph
rag-training ask "Atlas incident SLA" --index-path .rag/linked --mode bm25 --strategy auto --json
rag-training ask "Atlas incident SLA" --index-path .rag/linked --mode bm25 --strategy agent --trace --json
```

Indexing uses the selected embedding model. Both BM25 benchmarks run locally. The graph follows relative Markdown links and unique `[[Heading]]` or `[[filename]]` references from the strongest hit for up to two hops. It fills unused slots from the original ranking. External URLs are never fetched. This works best on deliberately linked documents. Unlinked text gains no additional edges. A graph hop can displace an otherwise relevant passage.

Agent mode sends the original question and current passages to the configured model on each decision, including during evaluation. The planner may follow links from one visible passage or issue a local BM25 lookup. It gets up to two tool executions and three planning calls before answer generation, excluding HTTP retries. It can finish by selecting known source IDs or abstain. Repeated actions, no progress or an exhausted budget produce no result. Malformed actions raise an error. Agent mode and `--corrective` are mutually exclusive.

Python callers can set `RAGPipeline(strategy="graph", top_k=3)` or `strategy="agent"`. The API uses the strategy on the server-configured pipeline. The sample evaluation rows include an optional `also` list of additional file and line references so recall measures coverage across the entire evidence chain.

## Corrective retrieval

Enable `--corrective` or `RAGPipeline(corrective=True)` to review evidence before answering.

```powershell
rag-training ask "Compare Starter and Pro support" --mode hybrid --corrective --trace --json
rag-training evaluate --mode bm25 --k 2
rag-training evaluate --mode bm25 --k 2 --corrective
```

Corrective retrieval sends the question and candidate passages to the configured model, including during BM25 evaluation. A complete review selects the required evidence. Conflicting evidence stops generation. For partial or missing support, a planner sees only the original question and can propose two distinct searches. The pipeline reviews new evidence together with the original results. It returns no passages if support is still incomplete, or if all required sources cannot fit the passage limit. Answering also abstains when its token budget excludes required evidence.

Allow up to three additional generation requests per question per mode before generation, excluding transport retries. Vector modes may send two additional search queries to the embedding model. The original query deadline covers the entire correction round. Provider errors and malformed reviews raise errors. Model judgments can be wrong.

Compare `negative_empty_rate` (higher is better on unsupported questions) with `answerable_empty_rate` (lower is better on supported questions), recall and latency. These are retrieval metrics. Use `--answers` for answer evaluation.

To integrate another provider or test offline, pass an `embedder(text)` callable that returns a numeric vector and a unique `embedding_model` identifier. The embedder receives the formatted document or query text. Use a separate `index_path` per corpus or embedding model. Pass a `generator(question, passages)` callable to customize answer generation. It must return a dictionary with a `claims` list, each claim containing `text` and an `evidence` list of `{"id": "S1", "quote": "..."}` objects.

## Section-aware indexing

Run `rag-training index docs` to replace a previous index with section-aware passages. This calls the embedding provider for each new passage. Existing indexes remain readable without new metadata.

Markdown headings marked with one to six hashes define sections. A heading immediately followed by a deeper heading contributes to the heading path without creating a separate title passage. Fenced code blocks keep heading-like comments as text. Plain text files use line-based splitting.

Each section is a logical parent. Retrieval returns individual children of up to 1,400 characters. Inspect `section`, `parent_id`, `parent_start`, `parent_end`, `child_index` and `chunk_id` on the results of `rag.retrieve()`. Parent ranges refer to the section's own text, excluding subsections. Parent and child IDs are scoped to a document version. Embeddings include the heading path, while quotes must match the original passage text.

## Hybrid retrieval

Use an existing index. The default for answering remains `fallback`.

```powershell
rag-training ask "How much unused PTO rolls over?" --mode hybrid --json
rag-training evaluate --compare-all --k 5
```

Python callers can pass `mode="hybrid"` to `rag.retrieve` or `rag.ask`. Hybrid search collects up to 20 candidates per method (more if K exceeds 20) from the same Qdrant generation. Each method adds `1 / (60 + rank)` to a point's score, starting at rank 1. Dense order breaks ties. The pipeline assigns citation IDs after fusion and truncation. A missing embedding falls back to BM25. No lexical matches leave dense order intact. Both paths require a readable index.

Comparison returns one JSON array covering BM25, dense, fallback and hybrid. It runs each mode independently and can make three embedding requests per question before any corrective searches. Dense mode requires a working embedding provider. Failed cases are recorded separately from abstentions.

## Context budgets and claim verification

By default, answers still require exact quotes. Enable additional checks with `ask`.

```powershell
python -m pip install -e ".[context]"
rag-training ask "How much PTO rolls over?" --mode hybrid --context-tokens 4096 --verify numbers --json
rag-training ask "Who can work remotely?" --verify semantic --json
```

Use `RAGPipeline(context_tokens=4096, verify="numbers")` from Python. The optional window estimates the generation request with tiktoken's `o200k_base` encoding, downloaded on first use. It reserves 2,048 output tokens and 256 framing tokens, counts the prompt, schema, question and serialized evidence, and skips whole passages that do not fit. If none fit, generation is skipped. Token counts can differ by provider or model. This estimate applies only to answer generation.

| Verification mode | Checks |
|---|---|
| `quotes` | Require valid citation IDs and verbatim quotes. |
| `numbers` | Also check digit-based quantities and common units against cited quotes locally. |
| `semantic` | Also send surviving claims, quotes and cited passage text to the configured language model in one additional request. Keep only supported verdicts. |

The numeric check is conservative. It can reject conversions or miss swapped relationships, dates and numbers written as words. Semantic review uses the same model as generation and can make mistakes. Invalid or missing verdicts raise an error. Neither extra mode changes retrieval metrics.

## Optional reranking and diversity

Install the CPU cross-encoder extra in your environment. Run from the repository root.

```powershell
python -m pip install -e ".[rerank]"
rag-training ask "Compare Starter and Pro support" --mode hybrid --rerank --mmr-lambda 0.7
rag-training evaluate --mode hybrid --k 2
rag-training evaluate --mode hybrid --k 2 --rerank
rag-training evaluate --mode hybrid --k 2 --rerank --mmr-lambda 0.7
```

Both options are off by default and work with every retrieval mode. Use a multi-passage index for comparisons. With fewer than two candidates, the scorer is skipped. FlashRank downloads `ms-marco-MiniLM-L-12-v2` into `.rag/models` on first use and scores query-passage pairs locally. First-run latency includes model setup. If scoring fails, answering logs a warning and uses retrieval ranks. Evaluation marks the case as failed.

Use `--candidate-k` to change the pool size (default 20, at least the requested result count). MMR uses existing Qdrant vectors and works without the extra. A weight of 1 keeps relevance order. Lower weights favor distinct passages. Try 0.7 and compare against your baseline.

```python
from rag_training import RAGPipeline
from rag_training.ranking import MiniLM

rag = RAGPipeline(top_k=4, candidate_k=20, reranker=MiniLM(), mmr_lambda=0.7)
passages = rag.retrieve("Compare Starter and Pro support", mode="hybrid")
```

## Evaluation dashboard and quality checks

After running evaluations, build a standalone report and open it locally in PowerShell.

```powershell
rag-training dashboard
Start-Process .rag/evaluations/dashboard.html
rag-training quality
```

The dashboard reads saved results when it is generated. Rebuild it after new evaluations. Select a dataset and run, compare metrics with matching historical runs and expand flagged questions to inspect claims, quotes and missing evidence. The file includes private evaluation data. Keep it in the ignored `.rag` directory.

The quality command writes `.rag/evaluations/quality.json` and exits with code 1 on failed checks. [The evaluation guide](EVALUATION.md) explains the default targets, frozen CI baseline, custom thresholds and GitHub Actions artifacts.

## Evaluate retrieval and answers

Every completed CLI benchmark saves `results.json` and `summary.csv` under a unique `.rag/evaluations/` directory. Override the parent with `--results-dir`. Detailed results can include questions, answers and source quotes. Keep them private. See [the metrics guide](EVALUATION.md) for definitions and examples.

To reproduce the local baseline, install the optional dependencies, download the public model files once, and run the following from the repository root.

```powershell
python -m pip install -e ".[evaluation]"
python -m rag_training.local_eval
rag-training evaluate --offline-docs docs --answers --compare-all --k 2
rag-training evaluate --offline-docs docs --answers --dataset datasets/robustness.jsonl --compare-all --k 2
rag-training evaluate --offline-docs datasets/linked/docs --dataset datasets/linked/questions.jsonl --strategy graph --answers --compare-all --k 3
```

Offline mode creates a temporary MiniLM index and extracts sentences locally. It leaves the active index unchanged. Without `--offline-docs`, enabling `--answers` sends questions and retrieved passages to the configured generator. Existing retrieval-only commands remain available.

From the repository root, with an index built from `docs`, run

```powershell
rag-training evaluate --mode bm25 --k 1
```

BM25 runs locally by default. Modes `dense` and `fallback` send questions to the configured embedding provider. Dense mode stops on embedding errors. Fallback mode measures the default retrieval path including any BM25 recovery. Corrective and agent evaluation call the selected generator.

Use `--dataset datasets/golden.jsonl` to select a JSONL file. Each row contains a question, an index-relative file and the one-based source lines required as evidence. Update labels and rebuild the index when source lines change.

The JSON report averages evidence line coverage and reciprocal rank of the first relevant passage over answerable questions at K. Empty line lists mark unanswerable questions. Their empty retrieval rate measures how often search returned nothing, independent of answer generation. P95 includes local index opening time.

The sample policy produces four sections after reindexing. Use K of 1 or 2 to see ranking differences. A legacy one-passage index can give perfect coverage for every answerable question. See the [implementation roadmap](ROADMAP.md).

## Provider references

- [Gemini embeddings](https://ai.google.dev/gemini-api/docs/embeddings)
- [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs)
