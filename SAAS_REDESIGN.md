# DocGems workspace redesign

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

v1.19.8 adds [Organizations](ORGANIZATIONS.md) for Supabase accounts. Apply migration 014 after 012, restart and verify shared access, invitation expiry and member removal before rollout.

Branch `feature/saas-redesign` starts at `8f6bdcf`. This redesign ships in v1.19.6. This work does not require a new environment setting, schema migration or reindex.

## Using the workspace

Choose **Get Started** or **Sign In** on Home to open the sign-in dialog. Escape closes the dialog. Password entry stays on Home. Google authentication continues through the configured provider. New accounts can upload from Dashboard. Returning users can continue a conversation, change knowledge bases or open Documents. The active workspace determines which documents and chats are available.

In Documents, select ready files and choose **Chat with selected**. In chat, open **Documents & analysis** to add files or inspect the available tools. Remove a selected file to narrow the list, or choose **Use all documents** to search the whole active index. Enter sends a question and Shift+Enter inserts a line break. Open citations to inspect sources. Use Chat history to find saved conversations and open a thread to rename, export, archive or delete it.

Use **Profile** for the display name and usage, **Preferences** for Private AI defaults and **Settings** for privacy, history, sessions and deletion. Appearance is available through the account menu on narrow screens. Admin tools remain separate.

## Architecture and phase inventory

1. The baseline used one FastAPI HTML response with inline JavaScript controllers, a separate admin portal and session-specific APIs. The baseline API tests passed. No frontend framework or new build system was introduced.
2. The public layout owns the introduction, interactive examples, evaluation guide and full footer. Login opens in a native dialog on Home with keyboard focus and a close button. Application pages share a collapsible navigation rail. Chat retains the conversation list, context controls and independent results viewport.
3. Page requests use FastAPI guards. Existing resource APIs still enforce account, role and workspace authorization. Valid return paths are allowlisted in the browser. Server responses containing session state use no-store.
4. Home waits for the document listing before offering a first upload. The header and hero reflect sign-in and deployment capabilities.
5. Dashboard shows current file and conversation counts, recent activity and the latest indexing job. File size totals describe the listed files only. Profile retains the account usage report.
6. Upload uses the configured count and size limits, a file picker, drop zone, batch transfer progress and indexing job polling. Invalid files are named. Users can confirm sending the valid subset. Server-side indexing remains atomic. Failed batches can be corrected and retried. The details URL uses a filename digest resolved against the active authorized listing.
7. Draft selection lives in tab storage keyed by account and workspace. Saved turns carry explicit file context inside the existing response storage and encryption boundary. The client checks readiness and blocks submission for stale selections. Older turns can use replay metadata. A missing historical scope is disclosed. History can search filenames, filter by last activity and show the latest selection.
8. Account forms retain their persistence APIs. Administration retains server-side role checks and existing user, audit, privacy and model tools.
9. The mobile drawer supports Escape, focus restoration and keyboard cycling. Existing appearance, contrast and reduced-motion controls remain available.
10. Automated regression results, screenshot links and unverified cases follow.

## Page loading

Signed-in HTML reuses the non-credential identity from the existing session check. The server still authorizes each data request. Account changes and expiration are rechecked by the account menu. Dashboard startup skips duplicate profile and session calls, model discovery, readiness and usage. Home requests only a file count. The initial document listing includes the last job state, so the browser only needs to poll while work is running. Private responses remain uncached.

The previous Private AI dashboard startup path issued ten API calls. Three intercepted browser loads now issued four each (workspaces, preferences, documents and chats). The first document row appeared after 195, 216 and 93 ms with a synthetic single-file workspace. These figures exclude real network and database latency. Login checks cover modal dismissal, clearing the password and resuming a protected chat URL.

## Routes and access

| URL | Access and behavior |
| --- | --- |
| `/` | Public including signed-in visitors |
| `/login` | Home with the sign-in dialog open for invited Google or existing password sign-in. Valid next destination or Dashboard |
| `/dashboard` | Signed-in accounts, local development or API entry |
| `/documents`, `/documents/upload`, `/documents/{id}` | Google account workspace or local development library. Details resolve only in the active listing |
| `/chat` | Signed-in workspace, local development or API key for the assigned index |
| `/chat/history`, `/chat/{id}` | Account and active workspace scoped. Static history takes precedence |
| `/settings`, `/profile` | Account deployment |
| `/preferences` | Private AI account deployment |
| `/admin` | Admin and super admin. Role-specific APIs retain their own checks |
| `/403`, unknown browser URL | Access denied or 404 with return links |

Legacy home fragments `#account`, `#personalPanel`, `#privacyCenter`, `#library` and `#chat-panel` navigate to Profile, Preferences, Settings, Documents and Chat respectively. Existing provider callback and API paths are unchanged. Unsupported modules are omitted from navigation. Local development stays loopback-only. API keys are still required for protected API calls in key mode.

## Files

| Area | Created or modified |
| --- | --- |
| Page delivery | `rag_training/api.py`, `pages.py`, `home.html`, `pyproject.toml` |
| New shared shell and layouts | `rag_training/workspace.html`, `workspace.js`, `workspace.css` |
| Account and administration | `rag_training/account_menu.html`, `admin.html`, `admin.py` |
| File metadata and saved scope | `rag_training/library.py`, `conversations.py`, `database_crypto.py` |
| Regression coverage | `scripts/check_workspace.py` (new), `scripts/check_answer_ui.py`, `tests/test_accounts.py`, `tests/test_auth.py`, `.github/workflows/rag-quality.yml` |
| Documentation | `README.md`, `ROADMAP.md`, this report and `output/redesign/` |

## Verification

Commands ran from the repository root using the project virtual environment. Database runs used disposable PostgreSQL on loopback with DOCGEMS_TEST_DSN supplied only to the test process. Both test servers were stopped.

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_api.py
.venv/Scripts/python.exe -m unittest discover -s tests -p test_auth.py
.venv/Scripts/python.exe -m unittest discover -s tests -v
.venv/Scripts/python.exe -m unittest discover -s tests -p test_accounts.py -k test_admin_portal -v
.venv/Scripts/python.exe -m scripts.check_answer_ui
.venv/Scripts/python.exe -m scripts.check_workspace
.venv/Scripts/python.exe -m compileall -q rag_training scripts tests
.venv/Scripts/python.exe scripts/check_release.py
.venv/Scripts/python.exe -m pip wheel --no-deps . -w .rag/redesign-build
.venv/Scripts/python.exe -m zipfile -l .rag/redesign-build/rag_training-1.19.5-py3-none-any.whl
git diff --check
```

- All 255 tests passed with PostgreSQL. The additional HTML denial assertions in the admin test passed in a focused rerun. API tests passed before and after the redesign. Some runs emitted existing SQLite resource warnings.
- The existing browser fixture passed at 1280 and 390 pixels. The routed fixture passed at 1280, 768 and 390 pixels with no page exceptions or detected document overflow on checked pages. Requests were intercepted with synthetic data.
- Coverage included signed-out and signed-in Home, permitted and external return targets, onboarding, processing, failure and retry, invalid file handling, upload to chat, details, back and forward, selection refresh, multiline send, saved context, unavailable files, profile save, privacy save, high-contrast dark appearance, keyboard drawer controls, admin navigation and sign-out. Password route guards, logout and cross-account denial were also exercised with TestClient.
- Compilation, release metadata, wheel build and whitespace checks passed. The wheel contains all three new frontend assets. No standalone lint or static-type command is configured in the Python project or CI workflows.
- Visual review of captured pages found a clipped sidebar and a low-contrast action. Both were corrected. The recorded interactions were automated.

## Remaining limits

No live Google OAuth, production database, real AI response, hardware keyboard on a phone, physical touch device, screen reader or hosted CI run was used for this branch. Browser checks do not certify accessibility or all combinations of zoom, keyboard and theme. Live session expiry, cross-tab behavior with real accounts, network interruptions during large transfers and legacy encrypted data upgrades still merit deployment checks.

The sign-in service has no self-service registration or password recovery. The file service reports modification times and batch jobs, without authoritative upload timestamps or per-file progress. Existing preview, organization, versions, reindex and delete controls remain available. No separate file rename or general original-file download API was added. Context is workspace-relative. Switch to the original knowledge base before opening links from another workspace. A filename digest is a locator, never an authorization token. The listing has no server pagination. The shell retains inactive controller elements for legacy behavior. No changes were made to model inference, payment rules or external integrations.

## Sanitized screenshots

Playwright generated these views using fixture documents and accounts. Run the routed fixture again to refresh local captures under `.rag/redesign/`.

| Page | Desktop | Tablet | Mobile |
| --- | --- | --- | --- |
| Visitor | [1280 px](output/redesign/visitor-1280.png) | [768 px](output/redesign/visitor-768.png) | [390 px](output/redesign/visitor-390.png) |
| Login | [1280 px](output/redesign/login-1280.png) | [768 px](output/redesign/login-768.png) | [390 px](output/redesign/login-390.png) |
| Home | [1280 px](output/redesign/home-1280.png) | [768 px](output/redesign/home-768.png) | [390 px](output/redesign/home-390.png) |
| Dashboard | [1280 px](output/redesign/dashboard-1280.png) | [768 px](output/redesign/dashboard-768.png) | [390 px](output/redesign/dashboard-390.png) |
| Documents | [1280 px](output/redesign/documents-1280.png) | [768 px](output/redesign/documents-768.png) | [390 px](output/redesign/documents-390.png) |
| Details | [1280 px](output/redesign/details-1280.png) | [768 px](output/redesign/details-768.png) | [390 px](output/redesign/details-390.png) |
| Documents Upload | [1280 px](output/redesign/documents-upload-1280.png) | [768 px](output/redesign/documents-upload-768.png) | [390 px](output/redesign/documents-upload-390.png) |
| Chat | [1280 px](output/redesign/chat-1280.png) | [768 px](output/redesign/chat-768.png) | [390 px](output/redesign/chat-390.png) |
| Answer | [1280 px](output/redesign/answer-1280.png) | [768 px](output/redesign/answer-768.png) | [390 px](output/redesign/answer-390.png) |
| Chat History | [1280 px](output/redesign/chat-history-1280.png) | [768 px](output/redesign/chat-history-768.png) | [390 px](output/redesign/chat-history-390.png) |
| Profile | [1280 px](output/redesign/profile-1280.png) | [768 px](output/redesign/profile-768.png) | [390 px](output/redesign/profile-390.png) |
| Preferences | [1280 px](output/redesign/preferences-1280.png) | [768 px](output/redesign/preferences-768.png) | [390 px](output/redesign/preferences-390.png) |
| Dark | [1280 px](output/redesign/dark-1280.png) | [768 px](output/redesign/dark-768.png) | [390 px](output/redesign/dark-390.png) |
| Settings | [1280 px](output/redesign/settings-1280.png) | [768 px](output/redesign/settings-768.png) | [390 px](output/redesign/settings-390.png) |
| Admin | [1280 px](output/redesign/admin-1280.png) | [768 px](output/redesign/admin-768.png) | [390 px](output/redesign/admin-390.png) |
