# Sign-in audit and session history

## Review your activity

Open your initials and choose **Sign-in history**. Google users can also choose **My profile → Privacy and security → View my sign-in history**. Use Previous and Next for pages of 50. Dates display in your local time zone. Check the sign-in result, estimated browser, platform, device class and the reason a session ended. Session duration measures elapsed seconds from sign-in, including idle time.

A warning about a different browser or device can reflect a browser update or an unfamiliar login. If you do not recognize an event, use **Sign out on all devices**, review your sign-in provider and contact the server operator. See [session management](SESSION_MANAGEMENT.md).

## Investigate events in the admin portal

1. Open **Admin portal → Audit log**. The tab shows the count of flagged events over the last 24 hours on dashboard refresh.
2. Set either or both UTC date bounds. The end day is included. Select an outcome, enter an exact action, or choose **Alerts only**. Use **Apply filters**. **Clear** returns to the full log.
3. Choose **Filter actor** or **Filter target** to follow an account alias. The alias filter matches either column. The portal uses random aliases. They are personal data and should be handled accordingly.
4. To investigate a specific alias, a super admin signed in within the last 15 minutes can choose **Identify actor** or **Identify target** and confirm. The displayed name and email clear after 30 seconds. Deleted profiles and unassociated failures have no current mapping. Lookups are logged.
5. Choose **Export CSV** or **Export Excel** to download the matching events, including pages beyond the visible page. Both admin roles need a sign-in within 15 minutes. Narrow the filters if more than 10,000 rows match. Exports keep aliases and exclude resolved names, email addresses and session identifiers. Store downloads securely and manage their deletion separately.

## What gets recorded

| Event | Meaning |
| --- | --- |
| login | Allowed or denied sign-in. Failures include local invalid credentials, local rate limits, failed Google callbacks, uninvited identities and suspended accounts. |
| logout | Current session ended by the user. |
| logout_all | One event per active session ended by all-device sign-out. |
| session_revoked | Device revocation, session limit, role or status change, deletion, or a local password session replaced or stopped. |
| session_expired | The lifetime elapsed. The recorded time is the expiry time even when cleanup runs later. |
| audit_identity | Admin identity resolution attempt after session and recent sign-in checks. |
| audit_export_csv, audit_export_xlsx | An authorized export was prepared. |

Google callbacks without a verified active identity are grouped under fresh, unmapped aliases. The server cannot observe failed attempts that stay entirely at Google, closing a browser tab or requests rejected before reaching authentication. Server and database outages can prevent recording. A browser label is inferred from the user agent and can be wrong.

**Alerts.** Each authentication store flags the fifth and subsequent failed sign-ins within ten minutes across that store. It also flags successful sign-ins when the estimated browser, platform or device class differs from the preceding successful sign-in for the account. These are indicators for review. An alert can be unrelated to an attack. Account-linked alerts appear on session load for 24 hours. The Google admin portal shows flagged events. Password deployments also write a generic warning to the server log. No external notification service is used.

## Deployment and retention

**Supabase requires migration 012.** Stop the API, back up PostgreSQL and apply [012_session_audit.sql](migrations/012_session_audit.sql) after 011 as migration owner. Restart the application and verify sign-in, personal history, sign-out and alias filtering using test accounts. The migration adds JSON metadata and a session deletion trigger. Existing events retain their aliases. Older events may lack device and duration data. The existing hourly task processes expired sessions and audit retention at startup and hourly. Earlier removal can occur at sign-in.

Set the following optional server environment values and restart to change policy.

| Setting | Default | Choices |
| --- | --- | --- |
| DOCGEMS_AUDIT_IP | off | off omits the address. masked stores only the direct peer's IPv4 /24 or IPv6 /48 network at sign-in. |
| DOCGEMS_AUDIT_RETENTION_DAYS | 0 | 0 preserves existing history indefinitely. Choose 30 to 3650 days to purge older events automatically. |

Forwarded headers are ignored by the audit code. Configure the server to use a trusted peer address. A reverse proxy or loopback deployment may show a shared network. No exact IP or raw user-agent text is written to these audit records. The coarse labels and optional network are readable operational metadata even when application content encryption is enabled. Review access logging separately. Changing IP recording affects new sessions. Earlier metadata follows retention.

**Review retention before enabling it.** The setting covers the full audit log, including earlier administrative actions. Expired rows are deleted permanently. The backend has no general delete grant on the audit table. The migration provides a restricted expiry function with a 30-day minimum. Backups and exports have separate lifetimes. Account deletion removes the alias mapping while retained audit events remain.

**Password deployments** keep a separate local journal at `.rag/password-audit.sqlite3` in the working directory. Use one server worker, a persistent volume and restricted file permissions. Usernames are represented by keyed aliases. Protect the journal and its stored key together. The server checks retention and session expiry on startup, shutdown and every minute. After an unexpected exit the next startup reconciles remaining sessions, so times are approximate. Password deployments have personal history and operator logs, without Supabase administrator roles or the PostgreSQL portal.

## API reference

- `GET /auth/history?offset=0` returns up to 50 personal events. Use the signed-in session, public session header and, for Google, the matching account header.
- `GET /admin/audit` accepts offset, start, end, alias, event, outcome and alerts.
- `POST /admin/audit/export?kind=csv` or `kind=xlsx` accepts the same filters and ignores pagination.
- `POST /admin/audit/identity/{alias}` resolves one existing profile after authorization.

Admin POST requests require same-origin JSON, the signed-in session and the matching DocGems account header. No route accepts another user's ID for personal history.
