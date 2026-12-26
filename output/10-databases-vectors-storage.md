# Databases, vectors, and storage

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Data stores and ownership

```mermaid
flowchart LR
    USER[Supabase account UUID] --> PROFILE[(docgems.profiles)]
    PROFILE --> SESSION[(sessions)]
    PROFILE --> CHAT[(conversations / turns)]
    PROFILE --> USAGE[(usage / quotas)]
    PROFILE --> PREF[(preferences)]
    PROFILE --> ORG[(organizations / memberships)]

    USER --> ROOT[Account filesystem root]
    ROOT --> DOCS[documents / versions]
    ROOT --> SETTINGS[workspace.json / active.json]
    ROOT --> INDEX[Qdrant generation]
    ROOT --> JOBS[document job spool]

    INDEX --> EMBED[(passage vectors + payload)]
    DOCS --> ENCRYPT[Optional AES-GCM document encryption]
    ENCRYPT --> OCI[Optional OCI object replicas]
    JOBS --> QUEUE[(SQLite local / PostgreSQL hosted jobs)]
```

## PostgreSQL responsibilities

| Concern | Tables / areas |
| --- | --- |
| Identity and profile | `profiles`, account roles, invite state, active status |
| Session and audit | password sessions, sign-in history, actor/target aliases |
| Chat | conversations, turns, branches, revisions, ratings |
| Usage and quotas | daily usage, plan settings, organization shared usage |
| Preferences | user preferences and workspace overrides |
| Privacy | retention rules, cleanup state, privacy administration |
| Organizations | organizations, memberships, invitations, grants |
| Personal notifications | `docgems.notifications` and `docgems.notification_preferences` in migration 017 |
| Document jobs | `docgems.document_jobs` in migration 016 |

PostgreSQL stores account and chat data. It does not hold the original document bytes or the vector index by default.

## Vector generation lifecycle

```mermaid
sequenceDiagram
    participant I as Indexer
    participant L as Lock
    participant S as QdrantStore
    participant C as Qdrant
    participant M as active.json

    I->>L: Acquire index lock
    L-->>I: Snapshot active generation
    I->>S: Read previous payloads
    I->>I: Reuse compatible chunks / embed changed chunks
    I->>C: Write private generation
    I->>M: Write temporary manifest
    I->>L: Re-check expected generation
    L-->>I: Publish manifest atomically
    I->>C: Retire previous generation
```

The store writes a complete private generation, then atomically publishes `active.json`. A concurrent writer can invalidate the expected generation and force a retry.

## Embedded vs cloud vectors

| Property | Embedded Qdrant | Qdrant Cloud |
| --- | --- | --- |
| Default | Yes | No |
| Data location | Application host | Configured remote cluster |
| Browser key | Not needed | Not needed |
| Server key | None | `QDRANT_API_KEY` / file / OCI source |
| Namespace | Local directory / model-specific path | Dedicated namespace + collection suffix |
| Isolation | Filesystem and generation scope | Application filters plus cluster credentials |
| Migration | Native local index | Offline migration with compare, apply, cleanup |
| Failure behavior | Local service / file access | No automatic backend switch |
| Backup | `.rag` snapshot | Qdrant snapshots + local metadata |

## Encryption and secret boundaries

```mermaid
flowchart TB
    ENV[Server environment] --> SOURCE{Secret source}
    SOURCE -->|Direct| DIRECT[Environment variable]
    SOURCE -->|File| FILE[Mounted secret file]
    SOURCE -->|OCI Vault| VAULT[OCI Vault OCID]
    DIRECT --> SERVER[Validated service]
    FILE --> SERVER
    VAULT --> SERVER

    SERVER --> DOC[Document key ring]
    SERVER --> DB[Database key ring]
    SERVER --> QD[Qdrant key]
    SERVER --> SUP[Supabase secret]
    DOC --> AES[Document AES-GCM]
    DB --> CIPHER[Database field encryption]
    QD --> REMOTE[Remote vector authentication]
    SUP --> ADMIN[Admin identity operations]
```

Key rules:

- Keep document and database key rings separate.
- Preserve old keys during rotation.
- Server-side secret files or OCI Vault are preferred for hosted deployments.
- `.env` must not be placed in the hosted data directory.
- Keep live environment files, secret mounts and key material outside documentation and Git.

## Durable document jobs

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running
    Running --> Complete
    Running --> Retry: retryable failure
    Retry --> Running
    Running --> Dead: attempts exhausted
    Queued --> Cancelled: cancel before start
    Retry --> Cancelled: cancel before start
    Running --> Recovering: stale heartbeat
    Recovering --> Retry
    Dead --> Queued: operator retry
```

The [storage and processing guide](../DOCUMENT_OPERATIONS.md) covers these shipped capabilities:

1. OCI encrypted document storage and migration.
2. Persistent local/PostgreSQL job queues and indexing workers.
3. Retry, recovery, progress, and upload status.
4. Recycle, expiry, lifecycle, and reconciliation.
5. Isolation, performance, security, and recovery validation.


## Notification and export retention

The inbox keeps visible events for up to 90 days and account deletion cascades to both notification tables. Rows contain event metadata. Email addresses are resolved from active profiles for delivery. The queue tracks provider acceptance, not final receipt.

The API scopes inbox queries by account and document queries by workspace. The backend role is trusted across accounts. Keep its credentials server-side. Exported reports leave the managed workspace, so handle downloaded files under the recipient's retention policy.
