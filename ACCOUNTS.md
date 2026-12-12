# DocGems v1.11 accounts and administration

Use a dedicated Supabase project with Google as the only enabled identity provider. The application creates a profile only for an invited, verified Google identity. Supabase may create its own Auth record before the application checks the invitation list. Limit Google OAuth test users or use a Supabase before-user-created hook if registration must also be restricted upstream.

## Provisioning

1. Install the API and CPU dependencies with `python -m pip install -e ".[api,local]"`. Follow the [local AI instructions](README.md#private-setup) for model setup.
2. Follow [Supabase's Google sign-in guide](https://supabase.com/docs/guides/auth/social-sign-in/auth-google). Register the provider callback shown by Supabase in Google Cloud, typically `https://PROJECT.supabase.co/auth/v1/callback`. Keep the Google secret in the Supabase provider configuration.
3. In Supabase Auth, allow the exact application callback, for example `https://localhost:8000/auth/callback`. Use a trusted HTTPS certificate for the application origin. See [PKCE flow](https://supabase.com/docs/guides/auth/sessions/pkce-flow).
4. Review and run [001_accounts.sql](migrations/001_accounts.sql), [002_conversations.sql](migrations/002_conversations.sql), [003_usage.sql](migrations/003_usage.sql) and [004_admin.sql](migrations/004_admin.sql) in the project SQL editor with a migration owner. The SQL creates the private docgems schema and a backend group role. Create a dedicated non-owner PostgreSQL login named docgems_app with a strong password using secure provisioning, then run `GRANT docgems_backend TO docgems_app;`. Keep this schema out of the exposed Data API schemas. The backend group has cross-account privileges within the schema, so only FastAPI may hold its credentials. It cannot edit or delete audit records. Keep credentials and session cookies out of logs.
5. Set the following values in your ignored .env. Use a direct or session-mode PostgreSQL connection and verify the server certificate with the Supabase CA. Use a URL-encoded password. Keep static RAG_API_KEY, RAG_TENANTS and RAG_USERS unset, and remove any AUTH_ENABLED=false setting.

```dotenv
APP_ENV=supabase
DOCGEMS_ORIGIN=https://localhost:8000
SUPABASE_URL=https://PROJECT.supabase.co
SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
DATABASE_URL=postgresql://docgems_app:PASSWORD@db.PROJECT.supabase.co:5432/postgres?sslmode=verify-full&sslrootcert=PATH_TO_CA
DOCGEMS_INVITES=owner@example.org,second@example.org
PRIVACY_MODE=private
ALLOW_EXTERNAL_AI=false
```

Start from the repository root. Substitute your certificate paths. Disable callback query logging in any reverse proxy as well.

```powershell
python -m uvicorn rag_training.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log --ssl-certfile cert.pem --ssl-keyfile key.pem
```

## First login and permissions

Sign in at the exact configured origin. Verify the owner's UUID and email under Supabase Authentication > Users. Set `DOCGEMS_BOOTSTRAP_ID` to that UUID, restart, and sign in again. Verify super_admin at My profile. Remove the bootstrap setting and restart to prevent re-promotion on future logins. No first-user privilege or role from editable Google metadata is accepted.

Sessions are opaque, HTTPS-only cookies with a maximum lifetime of one hour, capped by the provider token lifetime. Only digests are stored in PostgreSQL. Three sessions are allowed per account. Signing out revokes the current DocGems session. Role changes and suspension revoke all sessions for the target. Disabling someone directly in Supabase does not revoke existing DocGems sessions immediately. Suspend them in DocGems as well.

| Route | Access |
|---|---|
| GET /auth/google and GET /auth/callback | Browser login with a five-minute PKCE cookie |
| GET /auth/me | Own profile and role |
| POST /auth/me | Own display_name only, 1 to 80 characters |
| POST /auth/logout | End the current session |
| GET /admin/users and GET /admin/audit | Admin or super admin, 50 entries per page with offset |
| POST /admin/users/{uuid}/status | JSON active boolean. Admins can change ordinary users only. |
| POST /admin/users/{uuid}/role | JSON role string. Only super admins may assign user, admin or super_admin. |

Account and admin POSTs require a same-origin browser request and JSON. Self-administration is denied. Administrative changes and denied mutations record actor, target, action, timestamp and outcome.

## Admin portal

Upgrading from v1.10 requires running [004_admin.sql](migrations/004_admin.sql) in Supabase as migration owner before restarting. Earlier versions also need the intervening migrations in order. Existing profiles inherit the server defaults.

1. Sign in with an admin or super admin account and select **Admin portal**, or visit /admin on the configured HTTPS origin.
2. Search registered profiles by name, email or complete UUID. Select a result for usage and account controls. Registration still requires an invitation. Activating a suspended profile does not add it to the invitation list.
3. Admins can suspend, reactivate and adjust limits for ordinary users. Super admins can also change roles and manage other administrators. Nobody can change their own access or limits here. Role and status changes revoke the target's sessions.
4. **Save limits** replaces the account settings. Explicit quota values override the selected plan. Blank values inherit the plan. Server default follows PREMIUM_USER_IDS, and **Restore defaults** removes all overrides. Changes apply on subsequent requests without requiring a new login. No billing provider is involved.
5. Review **Audit log** for allowed and denied account actions. Copy a UUID into Users search to find the actor or target. Both lists use pages of 50.

The dashboard shows API and database connectivity, free disk space, account counts and the most recent job per user since restart. Refresh to update. Published means an active index manifest exists. This does not test AI providers or run a retrieval query. Usage is per selected user. File contents, filenames, vectors, questions and answers are excluded. Storage totals may be unavailable while indexing.

GET /admin/overview supplies dashboard counts. GET /admin/users accepts search and offset. GET /admin/users/{uid}/usage supplies metadata. POST /admin/users/{uid}/limits accepts optional plan (free or premium), storage_mb, documents, daily and monthly. Numeric overrides must be integers between 1 and 1,000,000,000. An empty object clears all overrides.

## Personal document management

1. Sign in and select **Upload Your First Doc**. Choose trusted PDF, DOCX, CSV, Markdown or TXT files with readable text. Select **Upload and index**.
2. Wait for the ready badge and open **Chat with my docs**. Queries use the last published index while a replacement builds.
3. Open **Manage my documents** to review files, replace a file by uploading the same name, or delete a file. Deleting the last file unpublishes the index and disables chat until the next successful upload. Earlier messages remain visible in the current page until reload.

The server checks the active session on each request, including progress polls. Its verified UUID selects `.rag/accounts/<uuid>/documents/` for files and `.rag/accounts/<uuid>/` for the index. Admin roles use their own libraries too. The development folder and RAG_DOCS_DIR are never selected in this mode. Private AI runs inference on the application host. Account services still use Google, Supabase and PostgreSQL.

**Upgrading a v1.7 pilot index** — Existing indexes remain searchable. Before the first change, copy the original source files for that account into its documents directory while the server is stopped. Verify ownership first. Reindexing or uploading rebuilds from that directory alone. Files available only in the previous index will drop out.

Use a single server worker with a persistent private disk. Keep the library outside public web roots. Restrict disk access to the application operator. Account isolation is enforced by the app. Files are not encrypted individually. Old vector directories are removed on a best-effort basis. Jobs and their progress are process-local, so let indexing finish before restarting. Set MAX_FILE_SIZE_MB, MAX_UPLOAD_SIZE_MB and MAX_UPLOAD_FILES as described in the README.

| Request | Purpose |
| --- | --- |
| GET /v1/documents | List personal files, index counts, revision and upload limits. |
| POST /v1/documents/upload?revision=… | Send multipart files under the files field with X-Document-Upload set to 1. |
| POST /v1/documents | Submit JSON with the current revision and action index or delete. Include the filename as name for delete. |
| GET /v1/documents/job | Read the current account's latest job. |

Both document POSTs require the configured Origin. The browser sends X-DocGems-Account to reject requests from a stale tab after an account switch. This header cannot select a different library.

## Saved chats and upgrading from v1.8

1. In the Supabase SQL Editor, run [002_conversations.sql](migrations/002_conversations.sql) once as the migration owner. Existing v1.8 installations already have the first migration. Keep the application login restricted to its existing role.
2. Install the updated package and restart DocGems. No new environment variables are needed.
3. Sign in and open **Chat with my docs**. The most recently updated conversation opens first. Select **New chat** to start another. A chat is created on the first successful response. Select a title to reopen it, then choose **Rename** or **Delete**.

In Supabase mode the browser sends questions to POST /v1/chats/send with an action (ask or retrieve), retrieval mode and optional chat_id. The server stores each completed question and response together. GET /v1/chats lists titles and GET /v1/chats/{id} restores the transcript. POST /v1/chats/{id}/rename takes a title and POST /v1/chats/{id}/delete takes an empty JSON object. Sessions are validated for every operation. A transaction-local owner ID scopes PostgreSQL row policies. Admins have no chat override. The server still needs trusted credentials.

**Privacy** — Even with local inference, PostgreSQL stores chat titles, questions, answers, matching passages and cited text. The database may be hosted remotely. Removing a document leaves historical replies intact. Delete a conversation to remove its turns from the active database. Database backup retention is separate. Earlier questions are displayed for reference and are not added to AI prompts. Direct /v1/ask and /v1/retrieve requests and other authentication modes remain stateless.

## Usage and plans

For an existing v1.9 installation, run [003_usage.sql](migrations/003_usage.sql) in the Supabase SQL Editor as migration owner. The application needs the new table before it accepts questions. Restart after updating the package or changing environment settings.

| Limit | Free default | Premium default |
| --- | --- | --- |
| Original file storage | 250 MiB | 2048 MiB |
| Documents | 25 | 250 |
| Questions per UTC day | 50 | 500 |
| Questions per UTC month | 1,000 | 10,000 |

Copy the quota settings from .env.example to .env to override these positive integers. Use the FREE_ or PREMIUM_ prefix with STORAGE_MB, MAX_DOCUMENTS, DAILY_QUESTIONS and MONTHLY_QUESTIONS. Set PREMIUM_USER_IDS to comma-separated profile UUIDs to assign premium access. Users without an explicit portal plan or premium UUID get Free, including administrators. This setting does not process payments.

**My profile → My usage** displays the signed-in account's GET /v1/usage totals. Warnings start at 80%. The server checks projected source sizes and counts after staging and before indexing. Replacements count once. Indexes, chat records and temporary files are excluded. Per-file and batch upload limits still apply. Lowering a quota keeps existing data and permits changes that do not increase an exceeded limit.

Accepted searches and questions across /v1/retrieve, /v1/ask and /v1/chats/send count once, even if no answer is found or inference fails. The server reserves each request before inference and returns HTTP 429 at either limit. Deleting chats or restarting does not reset counters. A new day starts at 00:00 UTC and monthly totals start on the first. Usage tracking begins at upgrade. Existing files count immediately.

Token totals combine local embedding input windows, Ollama prompt and output counts, and reported Groq or Gemini tokens from indexing and queries. These are informational, with no hard token cap. Missing provider counts and failed telemetry writes may understate usage. Daily records store only a profile ID, UTC date and counters. CLI and non-Supabase modes are outside this accounting.

## Testing

Run `python -m unittest discover -s tests`. PostgreSQL integration tests require DOCGEMS_TEST_DSN pointing at a disposable database with permission to create roles and schemas. They run the migration and create synthetic records. Never point this variable at a live database. CI provides a temporary PostgreSQL service. The Google exchange is simulated in tests. Before rollout, verify real sign-in, an uninvited identity, profile changes, logout, role revocation and account isolation on the configured HTTPS origin.
