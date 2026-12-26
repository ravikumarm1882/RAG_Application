# Organizations and shared libraries

**v1.19.10** [Qdrant Cloud is optional](QDRANT_CLOUD.md). Embedded storage remains the default. Verify isolation, migration, deletion and rollback with synthetic data before rollout.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

## Set up
In a Supabase installation, back up PostgreSQL and the account storage directory together. After migration 012 run [014_organizations.sql](migrations/014_organizations.sql) as schema owner in the SQL editor. Run the entire script once. Migration 013 is independent. Restart DocGems. Existing personal files stay personal. No new environment variables, external AI keys or reindex are required.

## Share a library
1. Sign in and open **Organizations**. Create a named organization. Ownership defaults to one organization and is configurable. Members can join others. Choose a non-sensitive name.
2. Expand **Manage workspaces, members and invitations**. Enter an email eligible under the deployment invitation list. Choose the least privilege needed and create an invitation. Send the code privately. DocGems can use [Resend or SMTP](NOTIFICATIONS.md) to send codes. If the recipient has disabled invitation emails, share the code privately. Use the short identifier to revoke a pending code.
3. The recipient signs in with the matching email and pastes the code into **Organizations** within 48 hours. Each code works once.
4. Choose **Open shared library**. Check the organization name and role before uploading. All members can read shared files, including files uploaded before they joined. Use **Switch library** to return to your personal library. Selection is per browser tab.
5. Check shared usage on the dashboard. Personal settings and profile usage remain personal.

| Role | Access |
| --- | --- |
| Viewer | Browse, preview, search and chat |
| Editor | Viewer access plus upload, organize, reindex, restore and delete |
| Admin | Editor access plus invite and manage editors and viewers, inspect members and revoke invitations |
| Owner | Admin access plus manage administrators and transfer ownership |

To change access, select the new role or **remove** and confirm. This cancels all pending invitations in that organization. Reissue any still needed. Transferring ownership makes the previous owner an admin. Before deleting an owner account, transfer to a member who does not own another organization. Owners can schedule deletion with a 30-day cancellation window. Operators complete the offline purge.

## Isolation and operations
The server checks membership on shared requests even for platform administrators. Each organization has a main library and optional additional isolated indexes under an org-prefixed UUID directory. Use one application instance for the storage root. Database policies use transaction-local identifiers set by the trusted backend. Keep database credentials server-side. Membership IDs, roles, organization names and counters are operational metadata. Only invitation proofs are stored.

Saved chats belong to the author in that organization. Removal blocks subsequent access, including personal export of those chats. It does not erase stored history, recall previous downloads or interrupt running work. Rejoining can restore access to retained history. Shared files remain with the organization. All members draw from one set of organization storage, document and UTC question limits. Rate limits still apply per account.

Before rollout, use two test accounts and an outsider. Upload a harmless unique phrase, verify search from the second account, verify the outsider cannot open the library, remove the second account and retry. Check personal files and counters separately. If access changes, reopen Organizations and select an available library.
