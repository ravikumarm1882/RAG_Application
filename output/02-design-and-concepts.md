# Design and concepts

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

Verification checks cited values, conditions and opposing rules. Reasons are request-local.

Comparisons search each selected file and require citations from all of them. Field and version review run locally. Hybrid ranking can prioritize literal matches within the selected files. The model router checks digests and available memory, with one optional backup. Vision and embeddings use separate settings.

## Two linked stores

Embedded Qdrant persists passages. A per-generation memory index can reuse normalized vectors, file membership and BM25 postings. File-scoped searches score only selected vectors. Optional HNSW applies to unfiltered searches from 1,000 chunks.

A Google profile owns database rows and a filesystem tree. The identity that joins them is the verified Supabase UUID. A static tenant name and a Google user ID are different namespaces.

```text
Supabase identity  -- verified UUID -->  profiles
                                           |
                     +---------------------+----------------+
                     |                     |                |
                 sessions             conversations     daily_usage
                                           |
                                         turns
   audit_logs records actor and target UUIDs independently.

.rag/accounts/<uuid>/                 default workspace
    documents/                        current originals
    workspace.json                    settings when saved
    active.json                       current index pointer
    workspaces/<workspace-uuid>/      another library and index
```

**Identity and history.** One profile can own many conversations. Each turn belongs to the same user as its conversation. The database stores the question, action and JSON response alongside optional feedback and revision. An existing answer can outlive its source file. Check the cited file version before applying old guidance.

**Personal defaults.** A profile can own one versioned user_preferences row across workspaces. Workspace overrides share this revision. A question overrides the workspace, which overrides the profile. Personal instructions require database encryption. Workspace ZIPs exclude personal preferences.

**Workspaces.** The literal `default` selects the original account directory. Other IDs must be canonical UUIDs. Workspace names can change independently of IDs. There is no workspace table. A workspace name accepts 1 to 80 characters, instructions up to 1,500, passage size 300 to 3,000 characters and retrieval depth 1 to 12. Defaults are 1,400 and 6. Reindex after changing passage size.

**Files and versions.** Optional AES-256-GCM protects originals and versions. The catalog, file names and indexed passages remain readable. Virtual folders, categories and tags organize the library. Replacements can preserve up to five earlier versions. A portable workspace ZIP contains current files, labels and settings. Treat it as plaintext. The password-protected account export serves a different purpose and includes retained history across workspaces.

> **Code path.** Follow `api.personal_entry` inside `create_app`, then `workspaces.directory`, `catalog.py`, `conversations.py` and `privacy.py`. Guide 04 maps the database grants and policies.

---

## Indexing and retrieval

### A document becomes searchable

1. The library validates uploads, target filenames and limits. It schedules work and exposes progress through `GET /v1/documents/job`. Polling checks access separately from question charging.
2. Parsers extract text or structured rows. PDF pages without selectable text can use OCR. Chunks preserve file and line ranges, and where available page, heading, source hash and parent/child identifiers.
3. Indexing reuses unchanged vectors where compatible. `store.py` writes a new generation of the embedded `passages` collection and publishes it through `active.json` under an index lock. Changed generations invalidate cached results. A concurrent change can require retrying the operation.
4. A pipeline defaults to a cache size of 128. The store caches query embeddings and candidate results in memory and copies cached values. The graph is tied to the current generation. Saved chat responses are separate from these caches.

**Answer customization.** A one-question presentation can override saved preferences. Private chat stores the selected files and style choices with the turn. Retry uses the current index. Explicit subject comparisons can use verified source lines directly.

**Private answer modes.** Quick selects up to three passages. Balanced keeps workspace depth and reranks comparisons. Deep Research doubles depth up to 12 and uses diversity ranking on up to 24 candidates. Each request keeps its own settings. All modes preserve file selection and citation validation.

### Retrieval mode versus strategy

| Selection | Effect |
| --- | --- |
| `bm25` / `dense` | Rank by lexical evidence or embedding similarity respectively. |
| `fallback` | Try vector search, then lexical search if embedding fails or no passages return. This changes retrieval, never the configured privacy policy. |
| `hybrid` | Combine ranked lexical and vector candidates using reciprocal rank fusion. This is distinct from hybrid AI hosting. |
| `standard` / `graph` | Return retrieval hits or expand from the strongest seed through up to two hops, then fill from the ranking. |
| `auto` | The web API uses this strategy. For one named seed, follow a unique path that adds requested evidence. Otherwise retain ordinary retrieval. |
| `agent` | A model planner can request bounded search or link actions. This is an explicit experiment with extra model calls. |

**Evidence contract.** The generator cites passage IDs and exact quotes. Validation rejects unknown IDs and missing quotes. Automatic mode checks quantities, negation, question coverage and conflicting amounts. An intermediate linked quote must include the actual link. Hidden destinations alone do not establish relevance. Claims may be rejected even when the source is relevant, particularly for paraphrases.

---

## How a report stays inside its workspace

1. The server resolves the session and selected workspace, then checks membership and access. File names must be distinct and belong to that library.
2. For text analysis, the server reads a snapshot without vectors and compares source hashes with the files. A changed document requires reindexing. Table tools read supported files directly.
3. The local analyzer selects excerpts, groups fields and orders explicit dates. It preserves quotes and page or line locations. Model-generated answers follow the separate claim verification path.
4. Downloads rerun the query against current sources. Browser printing uses what is displayed. If a document was reindexed after review, compare the new results before sharing.

With [durable processing](../DOCUMENT_OPERATIONS.md) enabled, the API stages changes, the worker rechecks access and the browser polls the job. The [personal inbox](../NOTIFICATIONS.md) records outcomes for the submitter. It does not grant document access.

## HTTP and interface behavior

The API factory registers routes according to access mode. Pydantic validates structured inputs. In the browser, `home.html` orchestrates the library, workspace picker, chat, evidence panels and account dialogs. `admin.html` calls privileged routes separately. Both use browser APIs and inline CSS and JavaScript.

### One authenticated request

```http
POST /v1/ask HTTP/1.1
Host: localhost:8000
Origin: https://localhost:8000
Content-Type: application/json
X-DocGems-Account: <signed-in-profile-uuid>
X-DocGems-Workspace: default

{"question":"When are invoices due?","mode":"hybrid"}
```

This schematic omits the session cookie and transport-generated length. The browser supplies them. The account header detects stale tabs and cannot authenticate a request. The workspace header selects an existing library. Tab storage remembers the current workspace and upload destination independently. File transfers use multipart form data with `X-Document-Upload: 1`. The UI uses upload progress and abortable requests.

| Signal | Handling and next check |
| --- | --- |
| `200` with `insufficient_evidence` | A valid query produced no accepted claims. Check the source, index and scope before changing models. |
| `401` / `403` | Check expired or changed accounts, invitations, roles, exact origin and request headers. |
| `411` / `413` / `415` / `422` | Check request length, size budget, content type and input shape. See FastAPI's `/docs` for the active routes. |
| `429` / `503` / `504` | Check limits, admission capacity, index or provider availability and timeout. Honor `Retry-After` when present. |

**Concurrency.** The factory defaults to four concurrent slots and a 60-per-minute limiter. Account quotas use separate UTC counters. Disconnect handling cooperates with cancellation checks. A stopped operation may surface as status 499. `runtime.py` tracks stages and deadlines. Trace output and evaluation artifacts should be treated as private.

---

## Route map and data lifecycle

Route names below are relative to the configured origin. The API factory registers the document library for local development and Google accounts. Only Google mode adds workspaces, saved chats, account privacy and administration.

| Surface | Requests and effects |
| --- | --- |
| Library | `GET /v1/documents` lists sources. POST to the same path for index, delete or restore. POST to `/v1/documents/upload` for files or `/v1/documents/labels` for organization. |
| Preview and analysis | `GET /v1/documents/preview` displays the requested source. `POST /v1/documents/analyze` selects files, task, language and optionally a page. Changed fingerprints can return 409. Reindex before retrying text analysis. |
| Workspaces | GET or POST `/v1/workspaces` lists or creates a workspace. Use the suffixes `/settings`, `/search`, `/export` and `/import` to configure, search, export or import. |
| Saved chat | `GET /v1/chats` lists conversations. A chat ID selects a transcript. POST actions handle rename, state, branch and delete. Turn-specific feedback and revision have separate endpoints. |
| Account | GET or POST `/auth/me` reads the profile or edits the display name. `GET /v1/usage` shows limits and usage. The dashboard warns at 80 percent. |
| Administration | `/admin` serves the portal. Admins inspect local models. Super admins can approve defaults and retry privacy cleanup. |
| Privacy | GET or POST `/v1/privacy` reads or changes preferences. POST `/v1/privacy/retention-preview` counts affected chats across workspaces. POST `/auth/logout-all` ends all sessions. GET `/auth/history` lists sign-ins. |

### Decisions that affect users

- **Coverage.** Generated analysis samples at most 12,000 indexed characters across the selection. It can return up to six items. Inspect original quotes, especially for translation and incomplete coverage.
- **Usage.** The service reserves a question before a chargeable operation. Retrieve, ask and model-based analysis share the allowance. Local quick summaries and table extraction do not consume it.
- **Privacy.** Account export and deletion require a session created within the last 15 minutes. The server blocks conflicting operations while it prepares the archive or erases data. Optional database encryption protects saved chat content, profile fields and device labels. Account deletion queues file and Supabase Auth cleanup. Pending jobs block re-registration and retry on startup and hourly.
