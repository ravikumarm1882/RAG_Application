# DocGems v1.7 account pilot

Use a dedicated Supabase project with Google as the only enabled identity provider. The application creates a profile only for an invited, verified Google identity. Supabase may create its own Auth record before the application checks the invitation list. Limit Google OAuth test users or use a Supabase before-user-created hook if registration must also be restricted upstream.

## Provisioning

1. Install the API and CPU dependencies with `python -m pip install -e ".[api,local]"`. Follow the [local AI instructions](README.md#private-setup) for model setup.
2. Follow [Supabase's Google sign-in guide](https://supabase.com/docs/guides/auth/social-sign-in/auth-google). Register the provider callback shown by Supabase in Google Cloud, typically `https://PROJECT.supabase.co/auth/v1/callback`. Keep the Google secret in the Supabase provider configuration.
3. In Supabase Auth, allow the exact application callback, for example `https://localhost:8000/auth/callback`. Use a trusted HTTPS certificate for the application origin. See [PKCE flow](https://supabase.com/docs/guides/auth/sessions/pkce-flow).
4. Review and run [001_accounts.sql](migrations/001_accounts.sql) in the project SQL editor with a migration owner. The SQL creates the private docgems schema and a backend group role. Create a dedicated non-owner PostgreSQL login named docgems_app with a strong password using secure provisioning, then run `GRANT docgems_backend TO docgems_app;`. Keep this schema out of the exposed Data API schemas. The backend group has cross-account privileges within the schema, so only FastAPI may hold its credentials. It cannot edit or delete audit records. Keep credentials and session cookies out of logs.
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

All POSTs require a same-origin browser request and JSON. Self-administration is denied. Administrative changes and denied mutations record actor, target, action, timestamp and outcome. The admin screens are a later phase.

Personal retrieval uses only `.rag/accounts/<verified-user-uuid>`. No shared development index or management routes are exposed. For an approved test account, an operator may prepare synthetic data with `rag-training index ./pilot-files --index-path .rag/accounts/UUID`. New accounts without an index show an empty state until personal document management is available. Private AI keeps model inference local. Account details still use Google, Supabase and the configured database.

## Testing

Run `python -m unittest discover -s tests`. PostgreSQL integration tests require DOCGEMS_TEST_DSN pointing at a disposable database with permission to create roles and schemas. They run the migration and create synthetic records. Never point this variable at a live database. CI provides a temporary PostgreSQL service. The Google exchange is simulated in tests. Before rollout, verify real sign-in, an uninvited identity, profile changes, logout, role revocation and account isolation on the configured HTTPS origin.
