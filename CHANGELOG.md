# DocGems changelog

[Published releases](https://github.com/ravikumarm1882/RAG_Application/releases) · [Release process](RELEASING.md)

## v1.20.6 — Documentation and visual guides

- Browse the [13 Markdown guides](https://github.com/ravikumarm1882/RAG_Application/blob/v1.20.6/output/06-visual-index.md) covering architecture, document processing, testing and deployment.
- Updated database setup through migration 017 and documented notifications, exports and reports.
- This documentation release requires no application, database or configuration changes. Existing PDF copies are unchanged.

## v1.20.5 — Document productivity and citation-backed reports

- v1.20.0 adds focused executive and detailed summaries while retaining Quick summary and model-generated summaries.
- v1.20.1 extracts labeled fields and creates chronological timelines from explicit dates.
- v1.20.2 adds automatic categories, keyword tags and possible duplicate review for selected files.
- v1.20.3 adds numeric analysis, interactive charts with source rows and trend statistics.
- v1.20.4 adds PDF, Word and Excel attachments for local tools. Use browser printing for multilingual PDF output.
- v1.20.5 assembles cited reports with key findings, actions, constraints, fields and dates.
- Refresh the API dependencies or rebuild the container for ReportLab. No new accounts, database migration or environment settings are required. See [document productivity](DOCUMENT_PRODUCTIVITY.md).

## v1.19.13 — Business email and notifications

- Added a personal notification center with unread counts, read controls, history and account-specific delivery preferences.
- Added optional Resend email for welcome messages, security events, invitations and document results. Existing SMTP invitation delivery and private code sharing remain available.
- Apply migration 017 after 016. Business email defaults to off. See [configuration and validation](NOTIFICATIONS.md). Live provider delivery and staging validation remain pending.

## v1.19.12.5 — Encrypted document storage, durable indexing and recovery

- Added optional OCI replicas, migration, scoped cleanup and tier changes in v1.19.12.1.
- Added PostgreSQL and local SQLite jobs, bounded indexing workers and supervision in v1.19.12.2.
- Added resumable single-file transfers, job history, cancellation and bounded retries in v1.19.12.3.
- Added recycle, expiration, reconciliation and growth estimates in v1.19.12.4.
- Added isolation, failover, concurrency and encrypted recovery checks in v1.19.12.5. Live Oracle and managed-service staging validation remain pending.
- See [deployment instructions](DOCUMENT_OPERATIONS.md) before enabling these settings. Hosted queues require migration 016 and document encryption.

## v1.19.12 — Monitoring, alerts and coordinated backups

- Added a super admin Operations dashboard with service health, latency, configurable alerts, acknowledgement, recovery history and optional SMTP delivery.
- Added an offline encrypted backup worker for PostgreSQL, documents, indexes and Qdrant snapshots, with local retention and optional OCI Object Storage uploads.
- Added authenticated archive previews, isolated recovery and a disposable Docker rehearsal for membership, tenant retrieval and session safety.
- Monitoring and scheduled backups are opt-in. See [Operations](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.12/OPERATIONS.md). No new database migration is required. Hosted SMTP, OCI uploads, live Qdrant Cloud snapshot permissions and Oracle staging remain unverified.

## v1.19.11 — Oracle Cloud Deployment Tooling and Automated Provisioning

- Added mounted storage, TLS, Ollama and restart checks plus interactive account and shared retrieval tests.
- Added a standalone PowerShell utility for bounded Oracle A1 capacity retries, automatic subnet discovery, one-time passphrase entry and duplicate checks.
- Extended AMD64 and ARM64 container checks to verify storage across replacement containers.

**Live staging validation remains pending.** Oracle API preflight passed. Hyderabad AD-1 reported insufficient A1 capacity. Public HTTPS, sign-in, local inference, shared access and restart recovery still require a live VM.

## v1.19.10.1 — Profile-aware readiness and legacy vector migration

- Accept local HTTPS application origins for development. Require hosted HTTPS domains in staging and production.
- Report profile, optional recommendations and connection results separately.
- Read passage counts from older embedded indexes during migration preview and transfer.

## v1.19.10 — Optional Qdrant Cloud vector storage

- Send only vectors and opaque identifiers to the vector database. Keep source passages and citations on the DocGems host.
- Add workspace isolation, migration checks, rollback, scoped deletion and recovery tools.
- Embedded Qdrant remains the default. See the [operator guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.10/QDRANT_CLOUD.md) before enabling remote storage.

## v1.19.9.3 — Performance, organization management and deployment profiles

- Add Linux Compose deployment, native ARM64 and AMD64 CI, file and OCI Vault secret sources and rollback tooling.
- Page document listings, defer summaries, measure workspace latency and offer launcher recovery.
- Manage organization lifecycle, invitations, restricted libraries, usage limits and audit history.
- Apply [migration 015](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.9.3/migrations/015_commercial.sql) after 014 before starting the updated service. See the [commercial upgrade guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.9.3/COMMERCIAL_READINESS.md).
- This combined release includes the v1.19.9.1 and v1.19.9.2 milestones. Validate the deployment on staging before production use.

## v1.19.9.2 — Organization management and isolation

- Add lifecycle controls, email invitations, restricted libraries, per-member caps, organization limits and activity history.
- Run migration 015 before startup.

## v1.19.9.1 — Performance and stability

- Page document listings, defer summaries, narrow encrypted search and expose service diagnostics and latency percentiles.
- Add launcher recovery prompts and bounded per-workspace caching.

## v1.19.9 — Cloud infrastructure readiness

- Add local preflight checks and optional read-only PostgreSQL verification for single-host deployments.
- Include shared libraries in offline document encryption and rotation.
- Provide Linux service and HTTPS proxy examples. Existing local deployments need no new migration.

## v1.19.8 — Organization management and tenant isolation

- Create or join a shared document library with email-bound invitations and four roles.
- Switch between personal and shared libraries. Keep conversations private and track shared usage separately.
- Apply migration 014 after 012 to enable organizations. See the [organization guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.8/ORGANIZATIONS.md).

## v1.19.7 — Performance and stability

- Reuse bounded PostgreSQL connections and page through saved history. The dashboard loads the five most recent conversation titles.
- Reuse document counts and summaries within an index generation. Compact views skip version history and document lists render 25 entries at a time.
- The Windows launcher checks service health and can restart its own web server without stopping Ollama.
- Refresh the API dependencies before restarting. Optional migration 013 adds workspace indexes. See the [performance guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.7/PERFORMANCE.md).

## v1.19.6 — Document workspace redesign and faster page loading

- Sign in from a dialog on Home and return to the page you requested. Navigate between Dashboard, Documents, Upload, AI Chat, History and account pages using the desktop sidebar or mobile menu.
- Start a chat with selected files and reopen saved conversations with their document context. DocGems flags missing files before you send a question.
- The Private AI dashboard fixture now makes four startup API calls, down from ten. Home checks file counts without loading the search index. Live performance depends on your deployment.
- No new environment variables, database migration or reindex are required. Restart DocGems after updating. See the [workspace guide and screenshots](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.6/SAAS_REDESIGN.md).

## v1.19.5 — Private AI inference controls

- Text and vision share one generation slot per process by default. Busy requests wait up to two seconds before receiving a retry hint.
- Operators can tune parallelism, wait time, generated tokens and model retention. Request metrics separate waiting from inference.
- No required environment change, migration or reindex. Review [inference controls](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.5/INFERENCE.md) before increasing concurrency.

## v1.19.4 — Answer quality and evidence verification

- Private AI checks dates, opposing policy terms, qualifying conditions and competing values in cited passages.
- Chat explains why answers were withheld or unsupported claims were omitted. Exports preserve the explanation.
- A labeled offline quality check measures unsupported answers and false abstentions. No new model, migration, environment setting or reindex is needed.

## v1.19.3 — Multi-document reasoning and comparison

- Attach files directly in chat or select indexed documents. Uploads persist in the active workspace, including in temporary chat.
- Compare fields across two to six files, review possible conflicts and missing values with source citations, and compare saved versions without restoring them. Export results as CSV or print to PDF.
- Private AI comparison questions check every selected file for supporting citations. Rule-based conflict flags require human review.
- No new database migration, model, environment variable or reindex is required.

## v1.19.2 — Advanced retrieval and selective reranking

- Private AI hybrid search now checks for stronger matches to quoted phrases, identifiers and related terms. Quick keeps its existing search path.
- The quality workflow compares evidence recall with the previous ranking on public fixtures and saves a paired report.
- No reindex, new API key, environment setting or database migration is required.

## v1.19.1.1 — Policy search and answer reliability

- Policy search now ignores common introductory phrases and document references when checking whether a passage answers the question.
- Private chat can show up to three matching excerpts when it cannot verify an answer or no approved model fits available memory. Empty searches and unverified answers have distinct messages.
- No database migration, reindex or configuration change is required.

## v1.19.1 — Intelligent local model routing

- Super admins can enable task preferences, resource-aware selection and one local retry for Private AI.
- Signed-in users can choose an approved model for one question when permitted. The in-app guide explains automatic and manual selection.
- Existing installations keep fixed defaults. See [routing setup and verification](MODEL_ROUTING.md). No migration or new environment settings are required.

## v1.19.0.1 — Account navigation and session management

- Sign out directly from the workspace or admin header. Open the keyboard-accessible account menu for role-specific links and all-device sign-out.
- Show a two-minute expiry warning and synchronize sign-out across browser tabs. See the [session guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.0.1/SESSION_MANAGEMENT.md).
- Review personal sign-in history, device context, reasons, duration and alerts. Administrators can filter audit events and export CSV or Excel. Identity lookup requires recent super admin authentication.
- Supabase requires [migration 012](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.0.1/migrations/012_session_audit.sql) after 011. IP masking and retention are optional. Review [deployment notes](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.0.1/SIGN_IN_AUDIT.md).
- Support four-part maintenance tags alongside existing three-part releases.

## v1.19.0 — Local model management

- Discover local Ollama models and inspect capabilities, sizes and service health in the Private AI admin portal.
- Let recently signed-in super admins run fixed diagnostics and approve generation and vision defaults by installed digest.
- Stage local embedding changes for restart and workspace reindexing. Existing environment defaults apply until first save. No new migration or environment setting is required. See [setup and recovery](https://github.com/ravikumarm1882/RAG_Application/blob/v1.19.0/LOCAL_MODELS.md).

## v1.18.4 — Workspace preference inheritance

- Set search, answer mode and writing defaults independently for each Private AI workspace. Inherited settings follow profile changes.
- View inherited values, override individual choices or return to profile defaults. One-question choices still take priority.
- Existing migration 011 is sufficient. Upgrade all workers together. See the [workspace guide](WORKSPACE_PREFERENCES.md) for storage and rollback considerations.

## v1.18.3 — Appearance and accessibility

- Preview themes, text scaling, contrast, motion and chat spacing in the workspace and admin portal. Save to a Private AI account or the current browser.
- Use skip links, visible focus, optional keyboard shortcuts and collapsible saved chats. See the [accessibility guide](ACCESSIBILITY.md).
- Start a temporary chat without changing account defaults. Existing saving restrictions remain in effect.
- Existing installations with migration 011 need no schema or environment changes.

## v1.18.2 — Advanced answer customization

- Choose an audience, template, section, tone, length and layout for one question or save defaults. View cited findings as steps, bullets or a table. Copy answers and tables.
- Regenerate, simplify or expand new Private AI replies using their original file scope and the current index. Temporary replies remain temporary.
- Verify supported price and response comparisons against subject-specific source lines. Return unambiguous reporting deadlines directly. Source wording may remain in its original language.

**Upgrade from v1.18.1**

Restart the application. Migration 011 remains sufficient. No new model, provider key or index rebuild is required. See the [guide and limitations](https://github.com/ravikumarm1882/RAG_Application/blob/v1.18.2/ANSWER_CUSTOMIZATION.md).

## v1.18.1 — Quick, Balanced and Deep Research

- Save a Private AI answer mode or select one for the next question. Existing accounts start with Balanced.
- Quick narrows simple lookups. Balanced selectively reranks comparison questions. Deep Research reviews more indexed passages and withholds answers when a generated claim fails validation.
- Explicit search methods and selected files still apply. Deep Research uses local documents only. It can miss evidence or abstain even when the documents contain the answer.

**Upgrade from v1.18.0**

Restart workers after upgrading. No new migration, model, provider key or reindex is required. See the [answer mode guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.18.1/ANSWER_MODES.md).

## v1.18.0 — Personal preferences for Private AI

- Save account-wide search, tone, length, format and language preferences. Language and writing choices are best-effort requests to the installed local model.
- Change answer backgrounds, chat text size and citation expansion. Use temporary replies without changing existing history or retention.
- Find inline help and a user guide in My profile. Personal instructions require database encryption. The password-protected account export includes preferences.

**Upgrade from v1.17.6**

Supabase operators must back up PostgreSQL, stop workers and run migration 011 after 010 before restarting. No document migration, reindex or new provider credentials are required. See the [user guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.18.0/USER_PREFERENCES.md) and [operator instructions](https://github.com/ravikumarm1882/RAG_Application/blob/v1.18.0/ACCOUNTS.md#private-ai-preferences).

## v1.17.6 — Retrieval latency and local inference

- Reuse local vector and BM25 indexes, apply file filters before scoring and cache repeated MiniLM rankings.
- Measure search, ranking, model generation and time to first content. Ollama streams internally and answers still pass citation validation before display.
- Opt into FAISS HNSW with the `hnsw` extra and `DOCGEMS_HNSW=1`. Approximate search can miss matches. The experimental private `DOCGEMS_EXTRACTIVE=1` mode can omit evidence on comparisons. Both options default to off.

**Upgrade from v1.17.5**

Restart workers after upgrading. No SQL, required environment changes or document uploads are needed. Republish older indexes to enable automatic in-memory search for small collections. See the [benchmark results and limitations](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.6/LATENCY.md).

## v1.17.5 — Privacy administration and audit aliases

- Super admins can inspect aggregate chat preferences, database encryption status, scheduled sweeps and outstanding account cleanup in the Privacy tab.
- Retry unfinished file or Supabase Auth cleanup for an existing job after a recent sign-in. Monitor attempts and jobs pending longer than 24 hours.
- Replace account UUIDs in historical and new audit events with random aliases. Existing events keep their timestamps, actions and outcomes.

**Upgrade from v1.17.4**

Stop API workers and back up PostgreSQL before applying migration 010 after 009. The historical audit identifier rewrite is permanent. Keep row-level security enabled. No key rotation, document migration or reindex is required. See the [operator guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.5/ACCOUNTS.md#privacy-administration-in-v1175).

## v1.17.4 — Chat and database field encryption

- Optionally encrypt saved titles, questions, complete responses and citations, answer revisions, profile emails, display names and session device labels.
- Search and branch saved chats in the server after workspace filtering. Account exports include readable content inside the password-protected archive.
- Preview database conversion, apply it in one transaction, verify protected rows and rotate keys separately from document storage.

**Upgrade from v1.17.3**

Apply migration 009 after 008 for Supabase, even without encryption. SQL alone does not encrypt data. Back up PostgreSQL and stop all workers before enabling or rotating `DOCGEMS_DATABASE_KEYS`. See the [operator guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.4/ACCOUNTS.md#database-encryption-in-v1174). No document migration or reindex is required.

## v1.17.3 — Document encryption and key rotation

- Optionally encrypt managed uploads, imported files and retained versions using AES-256-GCM. Previews and indexing decrypt sources in memory. Quotas and citation hashes use the original content.
- Preview an offline migration, apply it or resume it after interruption. Rotate keys by putting the new key first and keeping previous keys available through verification.

**Upgrade from v1.17.2**

Reinstall your existing extras. No SQL migration or index rebuild is needed. Existing installations stay plaintext until configured and migrated. Protect indexes, temporary storage and backups separately. See the [operator guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.3/ACCOUNTS.md#document-encryption-in-v1173).

## v1.17.2 — Account deletion and Supabase Auth cleanup

- Confirm deletion from Privacy and security after a recent sign-in. DocGems removes the profile, sessions, usage and chats, then cleans up account files and the dedicated Supabase Auth identity. Google accounts, audit records, invitations and backups remain.
- Failed cleanup retries on startup and hourly. The old UUID cannot sign back in. A still-invited email can start fresh with a new UUID after cleanup.

**Upgrade from v1.17.1**

Stop the API worker, apply migration 008 after 007 as migration owner, reinstall the existing extras and restart. Configure a server-only `SUPABASE_SECRET_KEY` for self-service deletion. Without it, deletion is disabled. See the [operator guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.2/ACCOUNTS.md#account-deletion-in-v1172).

## v1.17.1 — Chat retention and privacy preferences

- Choose 7, 30, 90, 180 or 365 inactive days, set a custom period from 1 to 3650 days, or keep saved chats until manual deletion. Turning off new chat saving is a separate control.
- Preview the number of chats that a rule would immediately remove across all workspaces. Shorter limits prompt for confirmation. A changed deletion set requires another preview.
- See the expiry date in saved chat lists and an in-app warning within seven days of expiry. Pinned and archived chats follow the same rule. No email notifications are sent.
- Run a background sweep when the API starts and then hourly. Existing retention rules still apply during chat and privacy access.

**Upgrade from v1.17.0**

No SQL migration or reindex is needed. Existing profiles retain their settings, including indefinite retention. New Google profiles default to 90 inactive days. Set `DEFAULT_CHAT_RETENTION_DAYS=0` before rollout to keep indefinite retention for new accounts. Reinstall with existing extras and restart one API worker. Review active rules before restarting because overdue chats may be removed immediately. See the [retention guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.1/ACCOUNTS.md#chat-retention-in-v1171).

## v1.17.0 — Document intelligence

- See automatic local summaries in the library. Select up to six documents for cited summaries, comparisons, structured facts, FAQs, practice quizzes, flashcards and translation. Longer documents use labeled samples.
- Index and preview Excel workbooks, PowerPoint decks and PNG, JPEG and WebP images. Extract tables and category-chart data locally. Download analysis results as JSON.
- Interpret individual images and PDF pages with an optional local Ollama vision model. Set OLLAMA_VISION_MODEL to an installed compatible model to enable this tool.
- Keep analysis scoped to the active workspace. AI runs use the existing shared question allowance. Local quick summaries and table extraction are free of question charges.

- Generated text tools sample up to 12,000 indexed characters across the selected files. Check the coverage indicator and original quotes before relying on a result.
- Private text analysis uses Ollama. Hybrid and cloud text analysis send selected excerpts and request context to Groq. Visual interpretation runs through local Ollama in every mode. OCR text follows the configured embedding policy.

**Upgrade from v1.16.0**

Stop the API, reinstall your existing package extras and restart the API. For a private Windows installation, run `.\.venv\Scripts\python.exe -m pip install -e ".[api,local]"`. No SQL migration or full index rebuild is required. Index newly supported files and reindex any document flagged as stale. Review development folders for previously ignored images and spreadsheets first.

**Optional local vision**

With the bundled Ollama server running, run `.\.rag\ollama\ollama.exe pull qwen3-vl:2b`. Set `OLLAMA_VISION_MODEL=qwen3-vl:2b` in `.env` and restart the API. Leave `OLLAMA_MODEL` unchanged for text. In **Manage my documents**, select one image or PDF, choose **Analyze → Interpret an image or chart**, select the page and language, then choose **Run tool**. Verify values against the original, especially small labels.

See the [tool guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.0/README.md#document-intelligence) and [API and account limits](https://github.com/ravikumarm1882/RAG_Application/blob/v1.17.0/ACCOUNTS.md#document-intelligence-in-v1170).

## v1.16.0 — Knowledge bases and workspaces

- Create, rename and switch between private workspaces in a Google account. Each has its own files, index, document versions, answer instructions and chat history.
- Choose or create an upload destination without losing the selected files. Confirm the workspace and any replacements before uploading. The current tab remembers successful destinations without switching chat.
- Configure passage size and retrieval depth independently. Reindex the affected workspace after changing passage size.
- Search across your workspaces by keyword for one question allowance. Results are grouped by workspace. Normal chat and file selection stay scoped.
- Export current files, labels and settings as an unencrypted ZIP. Import a trusted DocGems ZIP as a new workspace within upload and storage limits. The separate encrypted account export includes all workspaces, retained versions and chats.
- Storage, document quotas, usage limits and privacy controls remain account-wide.

**Upgrade** — Supabase deployments require [007_workspaces.sql](https://github.com/ravikumarm1882/RAG_Application/blob/v1.16.0/migrations/007_workspaces.sql) after 006. Stop the API, apply the migration, reinstall the existing extras and restart one worker. Existing files and chats remain in Default. No new environment variables or index rebuild are required. See the [workspace guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.16.0/ACCOUNTS.md#knowledge-bases-and-workspaces).

## v1.15.0 — RAG intelligence and accuracy

- Automatically follow relevant, unambiguous document links up to two hops. Selected-file searches remain scoped. CLI users can opt in with `--strategy auto`.
- Withhold answers with weak question coverage, incomplete linked citations, unsupported quantities or simple conflicts. Checks are heuristic and can reject valid paraphrases.
- Review direct versus partial wording matches and precise citation lines for unique excerpts. Existing conversations remain readable.
- Add eight labeled cases and a separate offline CI check. See the [benchmark results and limitations](https://github.com/ravikumarm1882/RAG_Application/blob/v1.15.0/EVALUATION.md#phase-15-automatic-retrieval).

**Upgrade** — From v1.14, reinstall with the existing extras and restart the API. No new migration, environment variable or reindexing is required.

## v1.14.0 — Advanced chat

- Search saved titles, questions, responses, personal edits and cited sources. Pin conversations or move them to the archive. Retention rules still apply.
- Branch at any saved reply. Editing and resending a question or regenerating a reply creates an independent branch using the current document selection. Retries count toward usage.
- Save a personal answer revision alongside the original answer and its citations. Rate a reply with thumbs up or down. Encrypted account exports include revisions, ratings and chat settings.
- Select a suggested follow-up to review before sending. Stop a pending request from the chat panel. Provider calls already in progress can finish and accepted questions still count.
- Download a saved transcript as Markdown or use Print / PDF. These copies include source excerpts and are unencrypted. Temporary replies are excluded.

**Upgrade** — Supabase installations require [006_chat.sql](https://github.com/ravikumarm1882/RAG_Application/blob/v1.14.0/migrations/006_chat.sql) after 005_privacy.sql. Reinstall the editable package with the existing extras and restart the API. No reindexing or new environment variables are needed. See the [advanced chat guide](https://github.com/ravikumarm1882/RAG_Application/blob/v1.14.0/ACCOUNTS.md#advanced-chat-in-v1140).

## v1.13.0 — Advanced document management

Organize files with virtual folders, categories and tags. Search indexed text, preview documents, open cited PDF pages and restrict chat to selected files. DocGems detects duplicate uploads, reads image-only PDF pages with local OCR and retains up to five previous versions for preview and restoration.

**Upgrade** — Reinstall the API extra, restart and reindex existing documents for OCR and version-aware citations. Retained copies count toward storage and are included in encrypted exports. No SQL migration is required. See the [document guide](ACCOUNTS.md#advanced-document-management).

## v1.12.0 — Privacy and account lifecycle

Google users can manage sessions, pause chat saving, set chat retention, clear saved conversations, export their data to an AES-encrypted ZIP and delete their DocGems account. Exports and account deletion require a recent sign-in. Existing chat saving and retention defaults remain unchanged.

**Upgrade** — Apply [005_privacy.sql](migrations/005_privacy.sql), reinstall the API extra and restart. Review [what deletion covers](ACCOUNTS.md#privacy-and-security), including separate identity providers, audit logs and backups.

## v1.11.0 — Admin portal

Admins can search profiles, suspend and reactivate ordinary users, assign plans and individual quotas, and review usage, indexing status and audit records. Super admins can also manage other administrators and assign roles. The portal excludes document and conversation content.

**Upgrade** — Run [004_admin.sql](migrations/004_admin.sql) as the migration owner before restarting. See the [admin guide](ACCOUNTS.md#admin-portal) for permissions and quota precedence.

## v1.10.0 — User quotas and usage tracking

Google users can check document storage, file counts, remaining question allowances and measured AI tokens in My profile. Warnings start at 80%. Free and Premium limits are configurable in .env. Daily and monthly limits use UTC and count accepted searches and questions, including failed inference attempts.

**Upgrade** — Run [003_usage.sql](migrations/003_usage.sql) as the migration owner before deploying. Review the [plan defaults](ACCOUNTS.md#usage-and-plans). Existing documents count toward storage immediately.

## v1.9.0 — Private chat history

Google users can start, reopen, rename and delete conversations from the chat sidebar. DocGems restores the most recent conversation with its answers, matching passages and citations. PostgreSQL row policies restrict chat access to the signed-in owner.

**Upgrade** — Run [002_conversations.sql](migrations/002_conversations.sql) as the migration owner before restarting. Saved replies and excerpts remain in PostgreSQL after document deletion, including in private AI mode. Delete the chat to remove its saved turns.

## v1.8.0 — Personal document libraries

Invited Google users can upload, replace, reindex and delete documents in their own library. Each account has a separate Qdrant index and indexing progress. Removing the last file clears the active index. Tests cover concurrent uploads with identical filenames, private retrieval and account changes.

Run one application worker with persistent storage. If you prepared a pilot index outside the library, follow the [upgrade instructions](ACCOUNTS.md) before uploading.

## v1.7.0 — Google sign-in and account roles

Invited users can sign in with Google through Supabase. PostgreSQL stores profiles and roles. Setup utilities verify database connections and configure passwords. Personal document management is still pending.

## v1.6.0 — Private AI by default

Run BGE or E5 embeddings locally and generate answers with Ollama. The browser, API and CLI share the same provider settings. Hybrid and cloud modes require explicit configuration.

## v1.5.1 — DocGems and page citations

The new DocGems landing page guides users from upload to chat. CSV uploads and PDF page citations make it easier to locate evidence. Added planning documents for multi-user access and administration.

## v1.5.0 — Document management and chat

Ask follow-up questions in an inline chat with visible history. Stream uploads with configurable limits and index documents in the background. Local users can replace documents.

## v1.4.0 — Browser sessions

Local development defaults to loopback access. Production users can sign in through HTTPS browser sessions. API clients can continue using bearer keys.

## v1.3.0 — Document search on the web

The RAG Training home page shows sample citations and provides access to authenticated document search.

## v1.2.0 — Evaluation dashboard

Review results in a private dashboard, compare them with historical runs and check for regressions in GitHub Actions.

## v1.1.0 — Evaluation reports

Local benchmarks measure ranking, grounding, robustness and cost. Saved reports let developers inspect individual cases.

## v1.0.0 — Linked-document retrieval

Two-hop passage graphs and bounded retrieval agents connect evidence across sources. Multi-source benchmarks test this behavior.

## v0.9.0 — Authenticated API

FastAPI endpoints serve retrieval and answers with tenant isolation and limits on concurrent requests.

## v0.8.0 — Evidence review

Corrective retrieval retries weak searches within a fixed budget. Evaluation tracks when the system declines to answer because evidence is insufficient.

## v0.7.0 — Provider resilience

Operation traces help diagnose failures. Deadlines, retry limits and circuit breakers bound calls to AI providers.

## v0.6.0 — Incremental indexing

Reuse document embeddings during updates. Query caches track index generations so refreshed indexes can return updated results.

## v0.5.0 — Answer verification

Limit the context sent for generation and check whether cited passages support claims and quantities.

## v0.4.0 — Passage ranking

Optional MiniLM reranking improves passage ordering. Maximal marginal relevance helps select diverse evidence.

## v0.3.0 — Hybrid retrieval

Combine keyword and vector results with reciprocal rank fusion. Added BM25 fallback, structure-aware chunking and retrieval evaluation.
