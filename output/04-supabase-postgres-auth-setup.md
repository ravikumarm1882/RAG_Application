# Supabase, PostgreSQL and Google Auth

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

This guide follows `APP_ENV=supabase`. Use a dedicated project and Google as the only enabled identity provider. DocGems authenticates through Supabase Auth, then connects to PostgreSQL with psycopg. Self-service deletion requires a server-only Supabase secret key.

## 1. Map the two redirects

```text
Browser         DocGems              Supabase Auth          Google
  | GET /auth/google |                     |                   |
  |----------------->| create PKCE         |                   |
  |<-- 303 + cookie -|                     |                   |
  |------------------- authorize --------->|--- consent ------>|
  |                                        |<-- provider code -|
  |<-------------- redirect to DocGems ----|                   |
  | /auth/callback   |                     |                   |
  |----------------->| code + verifier --->|                   |
  |                  |<-- verified user ---|                   |
  |<-- session + / --| write profile and session to PostgreSQL |
```

| Setting | Example for local HTTPS |
| --- | --- |
| Google web client, authorized JavaScript origin | `https://localhost:8000` |
| Google web client, authorized redirect URI | `https://PROJECT.supabase.co/auth/v1/callback` |
| Supabase Auth, Site URL | `https://localhost:8000` |
| Supabase Auth, allowed redirect URL | `https://localhost:8000/auth/callback` |
| Server's `DOCGEMS_ORIGIN` | `https://localhost:8000` |

Use the provider callback shown for your project, especially with a custom domain. Replace `PROJECT` with the project reference. Keep scheme, hostname, port and paths exact. Google returns to Supabase. Supabase returns to FastAPI.

> **Preparation.** Install the API and local extras in guide 03. Obtain a certificate trusted by the browser with a matching localhost name. Keep its private key separate from the CA certificate used for the database connection.

---

## 2. Configure the identity provider

### Google Cloud and Google Auth Platform

1. Create or select the Google Cloud project that will own the OAuth client. Open Google Auth Platform. Complete the branding fields, including app name, support contact and developer contact. Set the intended audience.
2. For an external app in testing, add the intended Google accounts as test users. This list and the DocGems invite list are separate checks. Configure publishing or verification as appropriate to the selected audience.
3. In Data Access, include `openid`, `https://www.googleapis.com/auth/userinfo.email` and `https://www.googleapis.com/auth/userinfo.profile`. DocGems requests the equivalent scope string `openid email profile`. It does not request Drive access.
4. Under Clients, create an OAuth client of type **Web application**. Add the application origin and the Supabase provider callback from the previous page. Save the client ID and secret privately.

### Supabase dashboard

1. In Authentication, open the Google provider settings. Enable Google, enter the web client ID and client secret, and save. Keep the secret in the provider configuration. Disable other providers for this installation.
2. Under URL Configuration set the Site URL and allow the exact application callback. Use a separate entry for each environment you intend to operate. Avoid wildcard production callbacks.
3. Record the project HTTPS URL and publishable key for FastAPI. The Google client ID is not the Supabase publishable key. Neither value supplies the PostgreSQL password.
4. Invite only intended email addresses through `DOCGEMS_INVITES`. Supabase Auth may create an identity before DocGems checks the invitation. Use the provider audience controls when upstream restriction matters.

**Configuration references.** [Supabase Google setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-google), [Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls) and [Google web server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) describe the console settings. The exact provider, callback and scopes are set in `rag_training/google_login.py`.

---

## 3. Provision the schema and roles

Run complete SQL files from `migrations/` in order using a migration owner in the project SQL editor. For an upgrade, verify the last applied migration and apply missing files in sequence. The application has no migration runner on startup. Keep `docgems` out of the exposed Data API schemas.

| File | Effect |
| --- | --- |
| `001_accounts.sql` | Creates the private schema, profiles, sessions, audit logs and the `docgems_backend` group. Revokes public access and grants backend privileges. |
| `002_conversations.sql` | Adds conversations, turns, owner checks and the composite foreign key that ties a turn to its owner's conversation. |
| `003_usage.sql` | Adds one usage row per profile and UTC date. Counters are nonnegative. |
| `004_admin.sql` | Adds the JSON object `profiles.quota_settings`. Empty settings inherit defaults. |
| `005_privacy.sql` | Adds history, retention, privacy acknowledgement, session UUID and device. Restricts profile deletion to a live matching session. |
| `006_chat.sql` | Adds pinned and archived flags, feedback of -1 or 1 and optional revision text. Grants updates on those fields. |
| `007_workspaces.sql` | Assigns old conversations to `default`, adds the workspace history index and restricts conversations and turns by workspace. |
| `008_account_deletion.sql` | Queues file and Auth cleanup for confirmed profile deletion. Retires deleted UUIDs. |
| `009_database_encryption.sql` | Adds protected payloads, a key verifier and deletion support for email digests. |
| `010_privacy_administration.sql` | Replaces historical audit IDs with aliases and adds cleanup job tracking. Back up first. |
| `011_user_preferences.sql` | Stores versioned personal and workspace preferences. |
| `012_session_audit.sql` | Adds device context, session end events and audit expiry. |
| `013_workspace_performance.sql` | Adds conversation indexes. Schedule a quiet period for writes. |
| `014_organizations.sql` | Creates organizations, membership and invitations. |
| `015_commercial.sql` | Adds team spaces, grants and commercial controls. |
| `016_document_jobs.sql` | Enables persistent hosted indexing jobs. Configure encryption before enabling the queue. |
| `017_notifications.sql` | Creates personal notices and notification preferences. Email delivery remains optional. |

### Create a runtime login once

After checking that the login does not already exist, use an authorized database administrator. The group is created by migration 001. The separate login is an operator step.

```sql
CREATE ROLE docgems_app LOGIN INHERIT
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT docgems_backend TO docgems_app;
```

Do not make the runtime login the table owner. Set its password in step 4. Migration 008 adds a deletion trigger and function. The anonymous role-creation block, built-in `gen_random_uuid()`, identity columns and cascading constraints do not synchronize profiles from `auth.users`. Python performs that synchronization at login.

---

## 4. Connect FastAPI to the project

Create the ignored `.env` in the repository root. Replace placeholders locally. Omit `RAG_API_KEY`, `RAG_TENANTS`, `RAG_USERS` and any `AUTH_ENABLED=false`. Leave `DATABASE_URL` completely absent when using the helper, even as an empty assignment.

```dotenv
APP_ENV=supabase
DOCGEMS_ORIGIN=https://localhost:8000
SUPABASE_URL=https://PROJECT.supabase.co
SUPABASE_PUBLISHABLE_KEY=<project-publishable-key>
DOCGEMS_INVITES=owner@example.org,reader@example.org
PRIVACY_MODE=private
DEFAULT_CHAT_RETENTION_DAYS=90
# Server only. Required to enable account deletion.
SUPABASE_SECRET_KEY=
ALLOW_EXTERNAL_AI=false
ALLOW_CLOUD_FALLBACK=false
```

### Session pooler with the repository helpers

1. In the project's Connect panel choose the session pooler on port 5432. Record its hostname and `postgres.PROJECT_REF` administrator name. Obtain the appropriate trusted CA bundle for the chosen endpoint and save it as `.rag/certs/supabase.crt`. Verify the certificate chain and hostname. See [Supabase connection options](https://supabase.com/docs/guides/database/connecting-to-postgres).
2. Use the activated environment in an interactive terminal. The password helper requires psycopg 3.3 with libpq 17 or later. Enter the host without a URI or port, admin username, CA path and hidden database password. The helper checks login permissions. Enter a distinct password of at least 20 characters and confirm with `SET` only for the intended project.
3. Run the URL helper. Enter the session pooler hostname and new application password. It tests the login and base tables, then appends a quoted, URL-encoded `DATABASE_URL` with `sslmode=verify-full` and an absolute CA path.

```powershell
python scripts/setup_db_password.py
python scripts/setup_database_url.py
```

**Alternative.** A manually provisioned direct connection uses the project's direct host and `docgems_app` login. The session pooler uses `docgems_app.PROJECT_REF`. Use database `postgres`, a percent-encoded password and verified TLS. The helper accepts standard Supabase pooler hostnames only. Restart after editing the server environment.

---

## 5. Understand the access boundary

PostgreSQL enables row level security on all six application tables. The backend group has broad rights on identity records. The application must authenticate and authorize each action before using that connection. Only the server should hold the runtime credentials.

| Table | Keys, relationships and effective policy |
| --- | --- |
| `profiles` | UUID primary key, unique email, display name, role and active state. Backend reads, inserts and updates. A restrictive delete policy requires `docgems.delete_session` to match an unexpired session for this profile. |
| `sessions` | Digest primary key, unique public session UUID, expiration, device and profile foreign key. Backend can select, insert and delete. |
| `audit_logs` | Time, aliases, outcome, action and audit details. See SIGN_IN_AUDIT.md for retention and exports. |
| `conversations` | UUID key, user, title, workspace, flags and update time. Owner policy uses `docgems.account`. A restrictive policy checks `docgems.workspace` when set. |
| `turns` | Identity key and composite owner/conversation reference. Stores question, retrieve or ask action, JSON response, feedback and revision. Owner policy plus a visible, matching parent are required. |
| `daily_usage` | Composite key of user and day. Owner-scoped select and insert, with updates limited to counters. |

**Database encryption.** Use 009 through 011 and the current converter to include personal preferences. To encrypt, back up, stop workers, set a separate `DOCGEMS_DATABASE_KEYS` secret and follow the offline conversion in ACCOUNTS.md.

**Document encryption.** For encrypted storage, keep `DOCGEMS_DOCUMENT_KEYS` in server secrets. Back up libraries and run `python -m rag_training.migrate_documents --accounts .rag/accounts` offline before applying with `--apply`. See ACCOUNTS.md.

**Chat retention.** New Google profiles default to 90 inactive days. Set `DEFAULT_CHAT_RETENTION_DAYS=0` for indefinite retention. Existing rules remain active. Startup and hourly cleanup can permanently delete overdue chats across workspaces.

**Transaction scope.** The Python handlers set account and workspace values with transaction-local `set_config`. Chat reads and writes include the workspace. Account-wide privacy operations can omit it to include all workspaces. These checks rely on server-set context rather than a browser-supplied SQL identity. Profile deletion cascades to sessions, chats and usage. Conversation deletion cascades to turns.

**Permissions.** Users manage their own data. Admins can manage ordinary users' status and limits. Super admins can assign roles and manage local models after recent sign-in. The management path blocks self-edits of this kind, serializes privileged changes and audits decisions. Role or status changes revoke the target's sessions. Administrative storage reporting exposes metadata, not a document reader.

---

### Verify the upgrade before enabling optional features

Run this read-only check as the schema owner. A null result indicates a missing table. Check grants and application access separately.

```sql
SELECT to_regclass('docgems.document_jobs') AS jobs,
       to_regclass('docgems.notifications') AS inbox,
       to_regclass('docgems.notification_preferences') AS preferences;
```

Use two test accounts to verify personal notices, role restrictions and document exports. The trusted backend can access multiple accounts. Keep its credentials on the server. [Notifications](../NOTIFICATIONS.md) describes delivery settings. Document productivity requires no migration beyond the existing account setup.

## 6. Start, sign in and verify

Use the Windows launcher or run the following from an activated terminal with Ollama already running. PowerShell backticks continue the command.

```powershell
python -m uvicorn rag_training.api:create_app --factory `
  --host 127.0.0.1 --port 8000 --workers 1 `
  --no-proxy-headers --no-access-log `
  --ssl-certfile .rag/certs/localhost.pem `
  --ssl-keyfile .rag/certs/localhost-key.pem
```

1. Visit `https://localhost:8000`. Sign in with an invited Google account. Verify its UUID and email in Supabase Authentication, Users. A first login does not confer administrative power.
2. Set `DOCGEMS_BOOTSTRAP_ID` to that UUID, restart and sign in again. Confirm `super_admin` in the profile. Remove the setting and restart to prevent future re-promotion.
3. Test another invited user. Verify separate libraries and chats, denied admin access, logout and session revocation. Keep OAuth codes and cookies out of server and proxy logs.

### What happens on sign-in

`GoogleLogin.client` constructs a server-side `SyncGoTrueClient` at the project's `/auth/v1` with the publishable key, in-memory PKCE storage, no persistent provider session and no automatic refresh. `/auth/google` sets a five-minute `__Host-docgems-pkce` cookie. The callback deletes it and exchanges the code and verifier.

The server checks confirmed email, Google provider, verified identity email and matching user ID. It checks the invite list and active status. Initial display name comes from the email prefix. Subsequent login updates email and last login, preserving edited names. A random `__Host-rag-session` cookie is Secure, HttpOnly and SameSite=Lax. Only its digest is stored. Lifetime is capped at one hour or provider expiry, whichever comes first. Up to three sessions are retained.

### Diagnose failures

- **Invalid origin** usually indicates a different host, port or scheme. Supabase POSTs also require the matching Origin header.
- **Access denied** warrants checking invites, identity verification and suspension. **Failed callback** warrants checking both redirects and restarting the sign-in flow.
- **Unavailable** warrants checking TLS, pooler credentials, grants and migration order. Sign out in the header or use the initials menu for all devices. Suspending a user in DocGems also revokes active app sessions.
