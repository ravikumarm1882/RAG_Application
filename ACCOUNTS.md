# DocGems v1.18 accounts, workspaces and document management

**v1.19.10** [Qdrant Cloud is optional](QDRANT_CLOUD.md). Embedded storage remains the default. Verify isolation, migration, deletion and rollback with synthetic data before rollout.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

The offline document migration includes organization libraries from v1.19.9. See [cloud setup and recovery](CLOUD_READINESS.md).

v1.19.8 adds [Organizations](ORGANIZATIONS.md) for Supabase accounts. Apply migration 014 after 012, restart and verify shared access, invitation expiry and member removal before rollout.

For v1.19.7 see [PostgreSQL pooling and optional migration 013](PERFORMANCE.md).

Saved Private AI chat turns can include an [evidence review](ANSWER_VERIFICATION.md). Explanations use fixed reason codes or an omitted count. Existing history, retention, export and temporary chat settings apply.

[Chat attachments and comparison](MULTI_DOCUMENT.md) use the active workspace. Uploads persist even in temporary chat. The local `matrix`, `conflicts` and `changes` tasks each use one question. Version review is read-only.

Only super admins can enable [local model routing](MODEL_ROUTING.md). When permitted, signed-in users can select an approved text model for one question in Customize answer. This choice is independent of saved profile and workspace preferences.

**v1.19.0.1 upgrade.** Stop workers, back up PostgreSQL and apply [012_session_audit.sql](migrations/012_session_audit.sql) after 011. See [sign-in auditing](SIGN_IN_AUDIT.md) for filters, export, super admin lookups, retention, optional masked network recording and alerts.

## Private AI preferences

Private AI administrators can view [local models](LOCAL_MODELS.md). Only super admins signed in within 15 minutes can run model diagnostics or save server-wide changes. User and workspace preferences cannot override model approval.

In v1.18.4, [workspace defaults](WORKSPACE_PREFERENCES.md) use the same revision as profile and appearance. Send the workspace header on GET `/v1/preferences` and POST `/v1/preferences/workspace`. Only explicit choices for the selected workspace appear in `overrides`. Personal exports include the complete map. Workspace ZIPs exclude it.

In v1.18.3, POST `/v1/preferences/appearance` with the current version and an appearance object updates only the signed-in account display settings. Include the same account and origin headers as other preference writes. The response contains appearance and version. [Display settings](ACCESSIBILITY.md) share the personal preference revision.

In v1.18.2, audience, template and section focus default to Automatic on older rows. No backfill is required. New private chat answers store the file selection, retrieval mode, answer mode and presentation choices inside the existing response field. These follow turn encryption, retention and export rules. Personal instructions are resolved at request time. See [customization](ANSWER_CUSTOMIZATION.md).

In v1.18.1, `preferences.answer_mode` accepts `quick`, `balanced` or `deep`. Existing rows without this field resolve to Balanced. The request override on private answers does not modify the stored row. For v1.19.0.1 also apply migration 012. See [answer modes](ANSWER_MODES.md) for API examples.

For every Supabase deployment, back up the database and stop the workers. After 010, run [011_user_preferences.sql](migrations/011_user_preferences.sql) as the migration owner. Restart all workers with v1.18.0. Verify that an invited Private AI account can save and reload **My profile → Private AI preferences**. Check that a second account has independent defaults. The migration creates an empty table with row-level security. No backfill, reindex or new environment setting is needed.

Without database encryption, ordinary preferences are stored as JSON text and the API rejects nonempty personal instructions. With database encryption enabled, the entire payload uses account-bound encryption. The current offline converter includes this table in conversion, rotation and verification. Use the current converter during future rotations. Preferences are included in account exports and cascade on profile deletion. Workspace bundles exclude personal settings.

Private AI account clients use `GET /v1/preferences` with the signed-in cookie and `X-DocGems-Account`. The result includes `preferences`, `version` and `instructions_enabled`. Send the complete preferences object and its version as JSON to `POST /v1/preferences`. Omitted settings revert to defaults. Send only the version to `POST /v1/preferences/reset`. A stale version returns HTTP 409. Reload before resubmitting. Explicit query modes override the saved search method. Passing `temporary: true` to chat send prevents that message from being saved. A false value cannot override temporary replies or disabled history.

See the [user guide](USER_PREFERENCES.md) for supported settings and limitations.

## Account setup

Use a dedicated Supabase project with Google as the only enabled identity provider. The application creates a profile only for an invited, verified Google identity. Supabase may create its own Auth record before the application checks the invitation list. Limit Google OAuth test users or use a Supabase before-user-created hook if registration must also be restricted upstream.

## Privacy administration in v1.17.5

**Upgrade.** Stop the API, take a protected PostgreSQL backup and run [010_privacy_administration.sql](migrations/010_privacy_administration.sql) after 009 as migration owner. Keep RLS enabled. Allow maintenance time for a one-time rewrite of existing audit identifiers. The migration preserves event IDs, times, actions and outcomes. Repeating it preserves the assigned aliases. Existing encryption keys and payloads stay unchanged. Restart the single worker.

**Audit log.** Both admin roles see random actor and target aliases instead of account UUIDs. Events for a profile share its alias, including historical events. Previously removed identities receive consistent aliases during backfill. New events for unknown IDs receive fresh aliases. The current mapping lives on the profile and disappears with it. Anyone with direct access to the profile table can still correlate active accounts. Times, actions and old backups can also reveal identity. Treat audit logs as pseudonymous personal data and protect backups. Recently signed-in super admins can resolve one alias at a time through an audited lookup.

**Admin portal → Privacy.** Only a super admin can use this tab. Refresh to see saving and retention totals, database encryption status, whether Auth cleanup is configured, and the last scheduled sweep in this worker. The sweep runs at startup and hourly. Unknown counts indicate an incomplete or failed check. Restarting clears this in-memory summary. The encryption indicator checks the configured verifier, not every stored row. Use the database verification command for a full check.

**Cleanup.** Pending jobs are listed oldest first by random job ID, with attempt counts, timestamps and separate file and Supabase Auth status. A job can appear in both pending counts. Jobs older than 24 hours are flagged in the aggregate. Last-attempt times before migration are unknown. Inspect storage permissions or the Auth configuration before retrying. Confirm **Retry cleanup** only when ready to permanently remove the remaining data. The retry requires a super-admin sign-in within 15 minutes. It cannot start a new deletion, select an account by UUID or restore deleted data. The audit event records the operator's request. Refresh the queue for the result. Scheduled retries continue independently.

## Database encryption in v1.17.4

Supabase installations must apply [009_database_encryption.sql](migrations/009_database_encryption.sql) once after 008 as migration owner. Leave row-level security enabled. The SQL prepares storage and a database verifier. It does not convert rows. If you want plaintext mode, leave `DOCGEMS_DATABASE_KEYS` unset and skip conversion. Document encryption has a separate key and remains independent.

**Protected fields.** AES-256-GCM protects profile email and display name, session device label, chat title, question, full response including citations, and personal answer revision. The application binds each payload to its table, owner and row identity. A new branch gets newly encrypted turns. Authorized users still see readable chats and password-protected account exports. Authorized administrators can still search profiles.

**Visible data.** The application keeps a deterministic SHA-256 email digest in the unique email column to enforce registration and deletion rules. Someone with database access can test guesses against it. Supabase Auth stores its own account data separately. IDs, workspace keys, timestamps, actions, ratings, roles, quotas, retention settings, usage and audit records remain readable. Protect database logs, old snapshots, backups, search indexes and server storage separately. Conversion does not erase earlier plaintext from backups or PostgreSQL history. This is server-side encryption. The running server can decrypt these fields.

### Enable and verify

1. Back up the database and confirm you can restore it. Stop every API worker, including older releases. Apply 009 if still needed. Do not restart an older application against converted data.
2. From the project root in your virtual environment run `python -m rag_training.migrate_database --generate-key` in a private terminal. Save the generated secret and a separate recovery copy securely. Never share the output or reuse the document key.
3. Set `DOCGEMS_DATABASE_KEYS` to the generated Base64 value in the private server environment or ignored `.env`. Each key must decode to 32 bytes. Use the same settings for migration and API. Check that `DATABASE_URL` points to the intended database with the application backend role. Process variables take precedence over `.env`.
4. Run these commands in order. Review the preview before applying. Even an empty database needs the apply step to activate its verifier.

```powershell
python -m rag_training.migrate_database
python -m rag_training.migrate_database --apply
python -m rag_training.migrate_database --verify
```

The preview counts rows without rewriting them. Apply converts profiles, sessions, conversations and turns in one transaction. Allow maintenance time and space for database writes. A failed transaction rolls back. If the connection drops during commit, verify the database state before retrying. Verification checks activation and authenticates each row with the current key. These commands do not print row content.

5. Restart only after successful verification. Check sign-in, search, saved replies and profile settings. New writes are encrypted automatically. Chat search scans visible turns on the server and may take longer for large histories.

### Rotation and recovery

Stop workers and back up first. Put the new key first and retain previous keys in the comma-separated setting `NEW_KEY,OLD_KEY`. Repeat preview and apply. Verify with only the new key before restarting. Retain old keys separately for restoring old backups. The server rejects account requests when the key configuration disagrees with the database verifier. Removing the setting does not decrypt a converted database. Restore matching keys and data if verification fails. Losing the keys can make protected content unrecoverable.

## Document encryption in v1.17.3

Encryption is optional. When configured, DocGems encrypts managed originals, saved versions and upload staging files using AES-256-GCM with a random nonce per write. Each document authenticates its library identifier and logical filename. Use the app to import or restore files. Renaming encrypted files or moving them across libraries by hand breaks authentication.

**Limits.** File names, sizes, labels, workspace settings, hashes, chat content, search indexes (including extracted passages), model caches, multipart spools and portable workspace ZIPs are outside this protection. The account export uses its own ZIP password. Protect the host, temporary storage, backups and indexes with volume encryption and access controls. Conversion cannot securely erase historical plaintext. Allow RAM for whole-file encryption and decryption, especially with concurrent large files.

### Enable and migrate

1. Stop the API and any writers. Back up the entire storage tree, including hidden files. Reinstall the existing package extras. Run commands from the project root with the virtual environment active.
2. Generate a random key in a private terminal with `python -m rag_training.migrate_documents --generate-key`. The output is a secret. Store it in a secret manager and keep a separate recovery copy. Never paste it into chat, source control, a browser or a command argument.
3. Set `DOCGEMS_DOCUMENT_KEYS` in the server environment or the private, ignored `.env` to the generated Base64 value. Use the same setting for the migration and API. Existing process variables override `.env`. Each key must decode to 32 bytes. Omit the setting entirely for plaintext installations.
4. For Supabase accounts run the following commands in order. Review the dry-run count before applying. The last command should report zero files needing rewriting.

```powershell
python -m rag_training.migrate_documents --accounts .rag/accounts
python -m rag_training.migrate_documents --accounts .rag/accounts --apply
python -m rag_training.migrate_documents --accounts .rag/accounts
```

For a single library substitute `--library PATH` for `--accounts .rag/accounts`. Choose the dedicated document directory, such as a private `RAG_DOCS_DIR`, never the repository or account root. The command processes supported sources recursively and retained versions. Newly created libraries initialize on first managed upload. Existing plaintext libraries require migration before encrypted uploads. Keep keys configured on every restart so new libraries also use encryption.

5. Restart and check a preview, an older version and a search result. Existing citations and logical storage quotas remain valid. No SQL migration or reindex is required.

### Rotate and recover

Stop writers and back up first. Set the comma-separated key list in the order `NEW_KEY,OLD_KEY`. New writes use the first key. Run the same dry run, apply and verification for every library. The apply step also rotates library markers, even for empty libraries. Test another dry run with only the new key before retiring previous keys from the server. Keep recovery keys for as long as corresponding backups exist.

The tool checks all selected libraries before rewriting, then replaces one file at a time. If interrupted, keep all keys and rerun the same command with `--apply`. Preserve `.docgems-key` and any `.docgems-key.pending` file with their library. Never delete a marker to bypass an error. If authentication fails, check keys and restore the affected files and matching marker from a trusted backup. Losing the keys or library marker can make documents unrecoverable.

## Account deletion in v1.17.2

Apply [008_account_deletion.sql](migrations/008_account_deletion.sql) after 007 before restarting the Supabase worker. Use a dedicated Supabase project. Deleting an Auth identity impacts every app sharing that project. Configure a dedicated [Supabase secret key](https://supabase.com/docs/guides/getting-started/api-keys) (`sb_secret_…`) as `SUPABASE_SECRET_KEY` in the server secret store only. Keep the publishable key separate. Never put the secret in browser code, logs or CI fixtures. Without this setting, sign-in works and new deletion requests are disabled. An invalid or revoked key can leave Auth cleanup pending.

**My profile → Privacy and security → Delete my DocGems account** requires a sign-in within 15 minutes and the exact phrase `DELETE ACCOUNT`. The last active invited super admin must appoint another first. Wait for queries and indexing jobs to finish. Export any files you need first.

The profile, sessions, chats, usage and cleanup request change in one transaction. After commit, the worker removes the local account directory across all workspaces and requests permanent [Supabase Auth deletion](https://supabase.com/docs/reference/python/auth-admin-deleteuser). The API returns `cleanup_pending` when work remains. Startup and hourly runs retry unfinished steps, including after a crash. Keep the same account storage mounted on the single worker. A missing folder counts as removed. A missing Auth user counts as removed only with a confirmed `user_not_found` response.

Inspect pending work as the operator with the following query.

```sql
SELECT user_id, requested_at, attempts, files_done, auth_done
FROM docgems.account_deletions WHERE email_digest IS NOT NULL;
```

For stuck jobs check directory permissions, the project URL, secret key and Supabase Auth logs. Correct the cause and restart or wait for the next sweep. Never manually clear pending rows to allow login. Completed records keep the retired UUID, request time, attempts and completion flags. The email digest is cleared when both steps succeed. Old UUIDs remain blocked, including delayed login callbacks. An invited email may return with a new UUID and an empty user profile after cleanup. Remove invitations and bootstrap configuration separately during offboarding.

Google accounts, invitations, audit logs, downloads, external provider records and backups remain. No secure overwrite is guaranteed. Review legacy `.deleting-` directories from earlier versions separately. The migration does not reconstruct old deletion requests.

## Chat retention in v1.17.1

In **My profile → Privacy and security**, choose how long to keep saved chats. Select **Preview deletion count** to see the impact across all workspaces before saving. A shorter period can permanently remove entire conversations and replies immediately. The count includes pinned and archived chats. Turning off new chat saving leaves existing expiry rules in force.

- Presets cover 7, 30, 90, 180 and 365 days. Custom accepts 1 to 3650. Keeping chats until manual deletion stores zero.
- Expiry is based on the last saved message. The chat list displays the local date and flags chats within seven days of their deadline, including archived matches in the warning count. This is an in-app notice on list refresh. There is no delivery guarantee or email notification.
- The API starts a background cleanup when it starts and repeats it hourly. Chat and privacy access also enforce expiry. Documents, backups and exported files are outside chat retention.
- Operators set `DEFAULT_CHAT_RETENTION_DAYS` in the server environment before restarting. The default is 90. This affects newly created Google profiles only. Existing users keep their preferences. The database schema default remains zero for direct inserts. Retention itself requires no new migration.

**API clients.** POST `{"retention_days":30}` to `/v1/privacy/retention-preview` with the authenticated account and origin headers. It returns `count`, `current_days` and `preview_id` without deleting chats. Display the impact and include the returned ID with `history_enabled`, `acknowledge` and `retention_days` in POST `/v1/privacy`. A shortening that removes chats requires a matching preview. On 409 refresh and ask again. GET `/v1/chats` includes `expires_at` or null for indefinite retention.

## Document intelligence in v1.17.0

Use **Manage my documents → Analyze → Document intelligence**. The current workspace determines which files are available. The [tool guide](README.md#document-intelligence) covers supported formats, sample sizes, privacy and optional local vision setup. Reinstall the existing extras and restart when upgrading from v1.16. No new database migration is required.

Development and signed-in account libraries expose `POST /v1/documents/analyze`. Use the same session, origin, account and workspace headers as document management. Supply one to six distinct file names from that library. Comparison requires two or more. For example, a request to generate Spanish FAQs uses the following JSON.

```json
{"task":"faq","files":["handbook.pdf"],"language":"Spanish"}
```

To interpret a chart on the second PDF page, send the following body to the same endpoint.

```json
{"task":"visual","files":["report.pdf"],"page":2,"language":"English"}
```

The response includes `description`, `file`, `page` and `source_hash`. Check the returned page against the original. For standalone images use page 1. Configure the vision model on the API host. Users access that model through DocGems without installing Ollama on their own devices.

- Text tasks are `summary`, `compare`, `facts`, `faq`, `quiz`, `cards` and `translate`. Choose a language for translation. Other tasks default to the source language. Returned items include label, text and citations. Empty items indicate insufficient validated evidence. The partial flag and character counts describe sampling.
- `tables` returns file names, labels and rows. `visual` accepts one image or PDF and a one-based page number (default 1). A visual description includes its source file, page and fingerprint. It is a model interpretation and should be checked visually.
- Account AI runs use one question from the shared allowance. Accepted attempts can count even if an operation later fails. Quick summaries and local table extraction do not use the question quota. The library lock prevents document replacement during analysis.
- The application does not save analysis results to chat history. Downloaded JSON includes extracted data and citations in plain text. Protect these copies separately.

## Knowledge bases and workspaces

Each signed-in account has a **Default** workspace. A workspace contains one knowledge base, an independent index, document labels and versions, saved chats and answer preferences. Workspaces are private to the account. Development, password and static API-key modes keep their existing libraries.

### Upgrade from v1.15

1. Finish any uploads and stop the API. Back up PostgreSQL and the persistent account directory together.
2. Apply [007_workspaces.sql](migrations/007_workspaces.sql) after 006 as the migration owner in Supabase. It assigns existing conversations to `default`, indexes workspace history and adds restrictive policies for conversations and turns. Keep the application connection on the non-owner backend role.
3. Reinstall the existing package extras and restart one API worker. For private Windows installations use `.\.venv\Scripts\python.exe -m pip install -e ".[api,local]"`. No new environment variable, source move, embedding download or default-library rebuild is required.
4. Check that Default still opens the original files and chat history. Create a second workspace and verify it starts empty.

### Using a knowledge base

- In **Knowledge bases**, choose **New workspace**, enter a name and optionally set instructions, passage size and search depth. Select **Create workspace**, then upload files using the usual document controls.
- **Active workspace** changes the entire document and chat view. Switching reloads the page and discards unsent drafts and file selections. The browser remembers the selection per account in the current tab. Finish uploads and searches before switching.
- In the upload panel, **Destination workspace** initially selects the active workspace. Choose another destination or use **Create new workspace** and **Create and select** to keep the files you picked. New destinations use the default index settings. The browser remembers the last successful destination separately for each active workspace and account in this tab.
- Check the file count, destination and any filenames to replace in the confirmation. Cancel keeps your selection and sends no files. A newly created workspace remains available even if you cancel its first upload. After indexing, the status names the destination. The visible file list, reindex control and chat still refer to the active workspace. Switch **Active workspace** to view or chat with files sent elsewhere.
- **Workspace settings** lets you rename a workspace, request a style or focus, adjust passage size (300–3,000 characters, default 1,400) and select passages per search (1–12, default 6). The new depth and instructions apply immediately. Reindex the workspace to apply a changed passage size to existing files. Instructions go to the configured answer provider, including Groq in hybrid or cloud mode. They cannot supply evidence.
- **Search across workspaces** runs local BM25 keyword searches and groups excerpts by workspace. Each accepted search uses one question from the shared allowance. Open a result's workspace to ask a cited question there. Regular chat uses the active workspace alone.
- **Import or export a knowledge base** creates a portable, unencrypted DocGems ZIP with current originals, labels, instructions and index preferences. Keep it private. Import accepts trusted DocGems ZIPs, creates a new workspace, adds a copy suffix on a name collision and indexes the documents before publishing. Review imported instructions before asking questions. The configured file, batch and file-count upload limits apply to portable transfers. Imports also need free account storage, file slots and staging space. Embedding follows the server privacy mode.
- The portable ZIP excludes chat history, old versions and vectors. Use **My profile → Privacy and security → Download my data** for an encrypted account export including all workspaces, histories, retained versions and settings. That archive uses a different format. Clearing all chats, retention and account deletion apply across workspaces.

### API and storage

Supply the active session, `X-DocGems-Account` and `X-DocGems-Workspace` on workspace, document, preview, job, readiness, search and chat requests. An omitted workspace selects `default`. Use a returned UUID for another workspace. The server resolves it under the authenticated account. Same-origin POSTs require JSON unless specified below.

| Endpoint | Behavior |
| --- | --- |
| GET /v1/workspaces | List the account's workspace IDs and settings. |
| POST /v1/workspaces | Create a workspace with a unique name. Optional fields are instructions, chunk_size and top_k. |
| POST /v1/workspaces/settings | Replace settings for the selected workspace. The response flags whether an existing index needs rebuilding. |
| POST /v1/workspaces/search | Send a question string of up to 500 characters. Returns groups of matching passages. |
| GET /v1/workspaces/export | Download the selected workspace ZIP. |
| POST /v1/workspaces/import | Send one multipart file under workspace with X-Document-Upload set to 1. Returns a new ID. |

Default keeps the original account directory. Other workspaces use `.rag/accounts/<account UUID>/workspaces/<workspace UUID>/`. Each contains its own documents and index. Settings live in workspace.json. Back up the whole account tree with PostgreSQL. The service shares question limits, document limits, retained-version storage, rate limiting and a document writer lock across each account. Wait for indexing to finish before starting a second library operation. Chat transactions set the account and workspace locally. Account-wide privacy operations use the account scope.

## Provisioning

1. Install the API and CPU dependencies with `python -m pip install -e ".[api,local]"`. Follow the [local AI instructions](README.md#private-setup) for model setup.
2. Follow [Supabase's Google sign-in guide](https://supabase.com/docs/guides/auth/social-sign-in/auth-google). Register the provider callback shown by Supabase in Google Cloud, typically `https://PROJECT.supabase.co/auth/v1/callback`. Keep the Google secret in the Supabase provider configuration.
3. In Supabase Auth, allow the exact application callback, for example `https://localhost:8000/auth/callback`. Use a trusted HTTPS certificate for the application origin. See [PKCE flow](https://supabase.com/docs/guides/auth/sessions/pkce-flow).
4. Review and run [001_accounts.sql](migrations/001_accounts.sql), [002_conversations.sql](migrations/002_conversations.sql), [003_usage.sql](migrations/003_usage.sql), [004_admin.sql](migrations/004_admin.sql), [005_privacy.sql](migrations/005_privacy.sql), [006_chat.sql](migrations/006_chat.sql), [007_workspaces.sql](migrations/007_workspaces.sql), [008_account_deletion.sql](migrations/008_account_deletion.sql), [009_database_encryption.sql](migrations/009_database_encryption.sql) [010_privacy_administration.sql](migrations/010_privacy_administration.sql), [011_user_preferences.sql](migrations/011_user_preferences.sql) and [012_session_audit.sql](migrations/012_session_audit.sql) in the project SQL editor with a migration owner. The SQL creates the private docgems schema and a backend group role. Create a dedicated non-owner PostgreSQL login named docgems_app with a strong password using secure provisioning, then run `GRANT docgems_backend TO docgems_app;`. Keep this schema out of the exposed Data API schemas. The backend group has cross-account privileges within the schema, so only FastAPI may hold its credentials. It cannot edit or delete audit records. Keep credentials and session cookies out of logs.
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
| GET /auth/history | Read your personal sign-in history in pages of 50 |
| GET /auth/session | Read the signed-in name, role, public session ID, remaining seconds and Google account ID when applicable |
| POST /auth/logout | End the current session. The menu sends X-DocGems-Session to reject stale actions. |
| POST /auth/logout-all | Revoke this account's DocGems browser sessions. Send same-origin JSON with X-DocGems-Session and, for Google, X-DocGems-Account. |
| GET /admin/privacy | Super admin, aggregate status and 50 pending jobs per page with offset |
| POST /admin/privacy/cleanup/{job_id}/retry | Super admin, recent session, matching X-DocGems-Account header and same-origin JSON |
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
5. Review **Audit log** for allowed and denied account actions. Compare aliases across events. User search accepts account IDs, not audit aliases. Both lists use pages of 50.

The dashboard shows API and database connectivity, free disk space, account counts and the most recent job per user since restart. Refresh to update. Published means an active index manifest exists. This does not test AI providers or run a retrieval query. Usage is per selected user. File contents, filenames, vectors, questions and answers are excluded. Storage totals may be unavailable while indexing.

GET /admin/overview supplies dashboard counts. GET /admin/users accepts search and offset. GET /admin/users/{uid}/usage supplies metadata. POST /admin/users/{uid}/limits accepts optional plan (free or premium), storage_mb, documents, daily and monthly. Numeric overrides must be integers between 1 and 1,000,000,000. An empty object clears all overrides.

## Personal document management

1. Sign in and select **Upload Your First Doc**. Choose trusted PDF, DOCX, XLSX, PPTX, CSV, Markdown, TXT, PNG, JPEG or WebP files. Image-only PDF pages use local OCR when enabled. Select **Upload and index**.
2. Wait for the ready badge and open **Chat with my docs**. Queries use the last published index while a replacement builds.
3. Open **Manage my documents** to review files, replace a file by uploading the same name, or delete a file. Deleting the last file unpublishes the index and disables chat until the next successful upload. Earlier messages remain visible in the current page until reload.

The server checks the active session on each request, including progress polls. Its verified UUID selects `.rag/accounts/<uuid>/documents/` for files and `.rag/accounts/<uuid>/` for the index. Admin roles use their own libraries too. The development folder and RAG_DOCS_DIR are never selected in this mode. Private AI runs inference on the application host. Account services still use Google, Supabase and PostgreSQL.

**Upgrading a v1.7 pilot index** — Existing indexes remain searchable. Before the first change, copy the original source files for that account into its documents directory while the server is stopped. Verify ownership first. Reindexing or uploading rebuilds from that directory alone. Files available only in the previous index will drop out.

Use a single server worker with a persistent private disk. Keep the library outside public web roots. Restrict disk access to the application operator. Account isolation is enforced by the app. Files are not encrypted individually. Old vector directories are removed on a best-effort basis. Jobs and their progress are process-local, so let indexing finish before restarting. Set MAX_FILE_SIZE_MB, MAX_UPLOAD_SIZE_MB and MAX_UPLOAD_FILES as described in the README.

| Request | Purpose |
| --- | --- |
| GET /v1/documents | List personal files, index counts, revision and upload limits. |
| POST /v1/documents/upload?revision=… | Send multipart files under the files field with X-Document-Upload set to 1. |
| POST /v1/documents | Submit JSON with the current revision and action index, delete or restore. Include name for delete or restore and the version ID as version for restore. |
| GET /v1/documents/job | Read the active workspace's latest job. |

Document POSTs require the configured Origin. The browser sends X-DocGems-Account to reject requests from a stale tab after an account switch. This header cannot select a different library.

## Advanced document management

Open **Manage my documents** in a signed-in account or the local development library. No database migration is required for v1.13. Install the updated API extra and restart before using PDF previews or scanned documents.

- **Organize** assigns a virtual folder, category and comma-separated tags. Reuse a folder name to group files. A slash can separate parts of a label. The underlying filenames remain unique across the library. Clear fields to unassign them.
- **Search** matches filenames, labels and text within indexed passages, ignoring case. Folder and category filters narrow the results. Select Clear to reset the filters.
- **Preview** renders PDF pages as images. PNG, JPEG and WebP previews show the image. TXT, Markdown, CSV, XLSX, PPTX and DOCX previews use extracted text in 8,000-character sections. DOCX formatting and images are omitted.
- **Chat with selected** searches the checked documents, including selections hidden by filters. The ready button scopes chat to a single document. The selection applies to subsequent questions on this page. Select **Use all documents** to widen it. Clients may send a nonempty files array of up to 250 exact library names on /v1/retrieve, /v1/ask and /v1/chats/send. Scoped queries skip graph expansion.
- **Open PDF** goes to the cited page. New indexes record source fingerprints. When a file changes, a recent citation can reopen the matching saved version. If that version is no longer available, preview reports it. Older citations without fingerprints refer to the current file.
- **Previous versions** retains the five most recent copies replaced through DocGems. Restore exchanges a prior version with the current copy and reindexes. Deleting the document removes its labels and versions. Versions use storage quota without increasing document count. Encrypted exports include them and their metadata. Changes made externally are not versioned.
- **Duplicate detection** rejects byte-identical uploads by SHA-256 within a batch or the current user's active files. Duplicate rejection cancels the batch. It does not compare other accounts.
- **Scanned PDFs** use RapidOCR locally on pages without extracted text. Check recognized text against the page before relying on it. Handwriting, low resolution and mixed text/image pages can reduce coverage. Very long scans may exceed the index time budget. Unchanged indexed PDFs reuse passages. Set PDF_OCR=false to turn off new recognition. Rebuild an existing index to re-extract unchanged pages.

Metadata and prior copies live under the private .docgems folder in each document root. Include this hidden folder in backups. GET /v1/documents accepts search. POST /v1/documents/labels accepts name, folder, category and tags. GET /v1/documents/preview takes name and a one-based page, plus an optional version ID or source_hash. Keep reverse proxy query strings out of access logs because these routes may contain filenames or search terms.

## Saved chats and upgrading from v1.8

1. In the Supabase SQL Editor, run [002_conversations.sql](migrations/002_conversations.sql) once as the migration owner. Existing v1.8 installations already have the first migration. Keep the application login restricted to its existing role.
2. Install the updated package and restart DocGems. No new environment variables are needed.
3. Sign in and open **Chat with my docs**. Pinned active chats appear first, followed by other active chats in order of recent activity. Select **New chat** to start another. A chat is created on the first successful response. Select a title to reopen it, then choose **Rename** or **Delete**.

In Supabase mode the browser sends questions to POST /v1/chats/send with an action (ask or retrieve), retrieval mode and optional chat_id. The server stores each completed question and response together. GET /v1/chats lists titles and GET /v1/chats/{id} restores the transcript. POST /v1/chats/{id}/rename takes a title and POST /v1/chats/{id}/delete takes an empty JSON object. Sessions are validated for every operation. A transaction-local owner ID scopes PostgreSQL row policies. Admins have no chat override. The server still needs trusted credentials.

**Privacy** — Even with local inference, PostgreSQL stores chat titles, questions, answers, matching passages and cited text. The database may be hosted remotely. Removing a document leaves historical replies intact. Delete a conversation to remove its turns from the active database. Database backup retention is separate. Earlier questions are displayed for reference and are not added to AI prompts. Direct /v1/ask and /v1/retrieve requests and other authentication modes remain stateless.

## Evidence in v1.15.0

Automatic retrieval runs inside the active account index. Selecting files keeps retrieval within that selection. Answers returned by `/v1/ask` and saved in `/v1/chats/send` can include `evidence_confidence` and precise excerpt lines. Direct quote means the answer wording matches the excerpts. Partial text match means some wording differs. Check the original sources for context. Personal revisions do not change the label on the original answer. Older chats remain readable without a label.

Upgrading from v1.14 needs no SQL migration. Reinstall with your existing extras and restart the API. Privacy mode, quota accounting and retention settings still apply.

## Advanced chat in v1.14.0

For Supabase upgrades from v1.13, apply [006_chat.sql](migrations/006_chat.sql) as migration owner, reinstall the package and restart the server. No new environment variables are needed.

- Search titles, questions, answers, edits and sources by typing a phrase and pressing Enter. Switch between active and archived results. Archiving and pinning leave retention rules unchanged.
- **Branch here** copies the transcript through the selected reply. **Edit & resend** and **Regenerate** copy the earlier turns and send a new question using the current document selection. Each retry uses the normal query allowance. A failed retry can leave a branch with only the earlier turns. Branches are independent. Deleting one leaves the others intact.
- **Edit answer** stores a personal revision separately. Citations refer to the original answer. Select the same thumb twice to clear feedback. The encrypted account export includes revisions, feedback and chat settings.
- **Markdown** downloads the saved conversation. **Print / PDF** opens the browser print dialog where you can choose Save as PDF. Both include saved excerpts and are unencrypted. Temporary replies are excluded.
- **Stop** aborts the browser request. The server checks disconnects between processing stages. Active provider calls may finish and accepted requests still count toward usage. A reply already being committed can remain in history.
- Follow-up suggestions use question and source templates. Selecting one fills the composer for review. No extra model call is made until you send it.

### Saved chat API

Use the signed-in session and matching `X-DocGems-Account` header. Send same-origin POST requests with JSON. Paths below are relative to `/v1/chats`.

| Request | Behavior |
| --- | --- |
| GET `?q=phrase` | Search up to 200 characters, case insensitive. Results include pinned and archived flags. |
| POST `/send` | Returns response, chat_id and turn_id. Both IDs are null when saving is paused. |
| POST `/{id}/state` | Set both pinned and archived booleans. |
| POST `/{id}/branch` | Supply turn_id and optional include (default true). Returns the new conversation ID. Ratings stay with the source. |
| POST `/{id}/turns/{turn_id}/revision` | Set revision to 1–6,000 characters for an answer, or null to remove it. |
| POST `/{id}/turns/{turn_id}/feedback` | Set feedback to 1, -1 or null to clear. |

### Restarting on Windows

On Windows, the [DocGems launcher](README.md#windows-launcher) handles routine startup and shutdown after setup.

From the repository root, use `.\.venv\Scripts\python.exe -m pip install -e ".[api,local]"` after upgrading a private installation. For private AI answers start `.\Start-DocGemsOllama.ps1` in a separate terminal if Ollama is stopped. This script starts only Ollama. Hybrid and cloud use Groq for answers.

Restart the HTTPS API using the Uvicorn command in the setup section with your certificate paths. Open the exact URL in `DOCGEMS_ORIGIN`. For example, if configured for `https://localhost:8000`, opening the numeric loopback address will return an invalid origin error. Routine restarts need no package installation or migration.

## Usage and plans

For an existing v1.9 installation, run [003_usage.sql](migrations/003_usage.sql) in the Supabase SQL Editor as migration owner. The application needs the new table before it accepts questions. Restart after updating the package or changing environment settings.

| Limit | Free default | Premium default |
| --- | --- | --- |
| Originals and retained versions | 250 MiB | 2048 MiB |
| Documents | 25 | 250 |
| Questions per UTC day | 50 | 500 |
| Questions per UTC month | 1,000 | 10,000 |

Copy the quota settings from .env.example to .env to override these positive integers. Use the FREE_ or PREMIUM_ prefix with STORAGE_MB, MAX_DOCUMENTS, DAILY_QUESTIONS and MONTHLY_QUESTIONS. Set PREMIUM_USER_IDS to comma-separated profile UUIDs to assign premium access. Users without an explicit portal plan or premium UUID get Free, including administrators. This setting does not process payments.

**My profile → My usage** displays the signed-in account's GET /v1/usage totals. Warnings start at 80%. The server checks projected source and retained version sizes and counts after staging and before indexing. Replacements count once. Indexes, chat records and temporary files are excluded. Per-file and batch upload limits still apply. Lowering a quota keeps existing data and permits changes that do not increase an exceeded limit.

Accepted searches and questions across /v1/retrieve, /v1/ask and /v1/chats/send count once, even if no answer is found or inference fails. The server reserves each request before inference and returns HTTP 429 at either limit. Deleting chats or restarting does not reset counters. A new day starts at 00:00 UTC and monthly totals start on the first. Usage tracking begins at upgrade. Existing files count immediately.

Token totals combine local embedding input windows, Ollama prompt and output counts, and reported Groq or Gemini tokens from indexing and queries. These are informational, with no hard token cap. Missing provider counts and failed telemetry writes may understate usage. Daily records store only a profile ID, UTC date and counters. CLI and non-Supabase modes are outside this accounting.

## Privacy and security

For the v1.11 upgrade run [005_privacy.sql](migrations/005_privacy.sql) as migration owner, install the updated API dependencies with `python -m pip install -e ".[api]"` and restart the HTTPS server. Use one application worker and keep the account root on a private persistent disk. Existing sessions may show Unknown browser until the next sign-in.

Open **My profile → Privacy and security**. The notice describes which systems process your data. You can record or withdraw acknowledgement of the current version and separately choose whether to save new messages. Saving is on by default. Disabling it keeps earlier chats and prevents new chat turns from being written to PostgreSQL. Usage counters and configured AI processing still apply.

- **Retention** applies to entire chats based on their last saved message. Zero keeps chats until deletion. Values from 1 to 3650 days take effect immediately, at startup, during chat and privacy access, and hourly while the server runs. Changing a title does not extend retention. Document files have no automatic expiry.
- **Devices** lists active DocGems sessions with approximate browser labels and sign-in times. Revoke one other session here. Use the header to sign out of this browser or the [account menu](SESSION_MANAGEMENT.md) to sign out everywhere. Google sign-in remains separate.
- **Export** requires a session less than 15 minutes old and an export password of 12 to 256 characters. Use an AES-capable ZIP reader. The encrypted account.json contains profile settings, session metadata, usage, conversations, turns and the original filename map. Numbered archive entries contain original documents. ZIP sizes and entry counts remain visible. The password cannot be recovered. Budget temporary disk and browser space for the archive. The application server receives the password over HTTPS. Do not log request bodies.
- **Delete all saved chats** removes chats and replies, including citations. It leaves documents, usage and sessions intact.
- **Delete account** follows the [account deletion and retry policy](#account-deletion-in-v1172). Export encryption does not encrypt live files or database fields. Use encrypted volumes and backups for storage protection.

The /v1/privacy endpoints require an active session and X-DocGems-Account matching that verified profile. POSTs also require the configured Origin and JSON. The database uses a transaction-local session digest for the restrictive profile deletion policy. Never expose the database login to clients.

## Testing

Run `python -m unittest discover -s tests`. PostgreSQL integration tests require DOCGEMS_TEST_DSN pointing at a disposable database with permission to create roles and schemas. They run the migration and create synthetic records. Never point this variable at a live database. CI provides a temporary PostgreSQL service. The Google exchange is simulated in tests. Before rollout, verify real sign-in, an uninvited identity, profile changes, logout, role revocation and account isolation on the configured HTTPS origin.
