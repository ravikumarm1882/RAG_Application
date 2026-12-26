# DocGems business email and notifications

## User guide

Sign in with a hosted DocGems account and open the account menu → **Notifications**. The number beside Notifications counts unread items. Select **Mark as read** on one entry or **Mark all as read** for all pages. Use Newer, Older and Refresh to navigate. Times use the device time zone. Entries expire after 90 days. Reading an item has no effect on its delivery.

Open **Notification preferences** in the dialog and save your choices. Each account controls its own settings, including administrators and super admins. Temporary development libraries and static password accounts do not have a personal notification center.

| Event | Inbox | Email |
| --- | --- | --- |
| First successful registration | Always | Once when Resend is enabled |
| Successful sign-in | Always | Security emails, initially on |
| Administrator changes role or access | Always | Security emails, initially on for active eligible accounts |
| Organization invitation | Existing active account | Invitation emails, initially on |
| Document processing completes or stops | Document updates, initially on | Document emails, initially off |

A first sign-in can produce both a welcome and a security message. If you do not recognize a sign-in, open Sign-in history, sign out on all devices and review your Google account. Document updates go to the submitting user, including in a shared library. Both the original indexer and the persistent worker report results. Normal automatic retries are silent. Consult Documents for detailed processing history.

Inviters use Organizations as before. Give the recipient the single-use code privately if the application returns it. Codes expire after 48 hours. The inbox does not expose the code. Resending replaces the previous invitation. Old notices are history and do not prove a code remains valid. A brand-new recipient without a profile can receive an invitation by email before signing in.

## Operator setup

1. Back up the database. Apply [017_notifications.sql](migrations/017_notifications.sql) as schema owner after 016. Restart the API and any separate indexing workers. With no migration, the menu stays hidden. Existing accounts receive no retroactive welcome.
2. Leave DOCGEMS_EMAIL_PROVIDER=off for inbox-only testing. Existing SMTP invitation and operations settings remain independent. To prevent all external mail during tests, leave SMTP unconfigured as well.
3. To enable Resend, verify the sending domain and create a sending key limited to that domain. Configure the API and workers with the same provider and sender. Use a separate staging domain, key and approved test addresses. Keep the existing HTTPS DOCGEMS_ORIGIN.

```dotenv
DOCGEMS_EMAIL_PROVIDER=resend
DOCGEMS_EMAIL_FROM=notifications@example.org
```

Replace the example sender. Supply RESEND_API_KEY privately using exactly one source. For local development use the ignored .env file. For hosted file-based deployment place the key in the profile secret directory under resend_api_key and pass DOCGEMS_RESEND_FILE=yes to deploy/service.sh on every invocation. For OCI Vault use RESEND_API_KEY_OCID with the Vault profile. Keep keys out of Git, screenshots, logs and browser code. Restart services after changes.

## Delivery and privacy

Resend receives the recipient address, sender, subject and plain text. Invitations include a confidential code. Other emails contain a generic event description, timestamp and application URL. They omit document names and contents, questions, answers, workspace identifiers and device metadata. Review your organization's external processing policy before enabling mail, including when using Private AI.

Resend handles invitation delivery immediately when enabled. An API error rejects the invitation transaction. Review provider settings and retry from Organizations. When Resend is off, the existing invitation SMTP path can still send. There is no automatic cross-provider resend on delivery errors. Operator alerts continue through the original SMTP workflow.

The API checks a persistent PostgreSQL queue for other emails. It resolves the active recipient and checks preferences before sending. Temporary transport errors, rate limits and server errors use bounded backoff with the same idempotency key. The normal limit is five attempts. Messages older than 12 hours are suppressed. Turning off Resend pauses pending email and newly created messages remain inbox-only. Before restoring a production archive into staging, disable all external mail. Do not enable it against restored production recipients.

The service records provider acceptance, not mailbox receipt. Review the provider dashboard for bounces and final delivery. For aggregate troubleshooting as a database operator run

```sql
SELECT kind, delivery, count(*) FROM docgems.notifications
GROUP BY kind, delivery ORDER BY kind, delivery;
```

The trusted backend has access to the notification tables. The personal API scopes each query to the authenticated account and checks its account header. Personal export includes visible notifications and preferences. Profile deletion cascades to both tables. Existing encrypted backup retention still applies.

## Validation

Run the disposable [Docker lab](DOCKER_LAB.md), Python tests and python -m scripts.check_answer_ui. The tests simulate provider responses. Before live rollout verify an approved test invitation, first login, security alert, processing failure and opt-out against controlled staging accounts. Review the [Resend send API](https://resend.com/docs/api-reference/emails/send-email) and [idempotency documentation](https://resend.com/docs/dashboard/emails/idempotency-keys).
