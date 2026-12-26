# Development checkpoint and release history

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Released capabilities

The v1.20.6 documentation update covers the combined [v1.20.5 productivity release](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.20.5). The [roadmap](../ROADMAP.md) tracks later work.

```mermaid
flowchart LR
    A[Storage and workers] --> B[Business email and inbox]
    B --> C[Document productivity]
    C --> D[Documentation update]
    D -.-> E[Planned subscriptions and entitlements]
```

| Release | Capability | Operator action |
| --- | --- | --- |
| [v1.19.12.5](../DOCUMENT_OPERATIONS.md) | Encrypted replicas, durable jobs, resumable transfers, lifecycle and recovery | Apply 016 for hosted queues and verify keys and storage. |
| [v1.19.13](../NOTIFICATIONS.md) | Personal inbox, security and document events, optional email | Apply 017. Test a verified sender with authorized recipients. |
| [v1.20.0–5](../DOCUMENT_PRODUCTIVITY.md) | Summaries, extraction, classification, numeric analysis, exports and cited reports | Refresh API dependencies for ReportLab. No new accounts or SQL changes. |

## Review a report

```mermaid
sequenceDiagram
    participant User
    participant API
    participant Library
    User->>API: Select documents and request a report
    API->>Library: Resolve workspace and verify source hashes
    Library-->>API: Current indexed passages
    API-->>User: Findings with page or line citations
    User->>API: Request a Word, Excel or PDF attachment
    API->>Library: Recheck selection and current sources
    API-->>User: Download attachment
```

## Verification and next steps

The [testing guide](05-testing-overview.md) explains how to reproduce the account, export and browser checks. The source release passed quality, container compatibility and publication workflows. Live deployment remains a separate operation.

- Validate Oracle capacity, volume mounts, Vault permissions and application restart behavior.
- Exercise OCI replica migration, remote Qdrant snapshots and a restore with independent staging resources.
- Verify Google sign-in, invitation delivery, email preferences, scheduled backups and operational alerts with approved test accounts.
- The next planned product milestone is v1.21.0, subscription plans and feature entitlements. Its implementation is outside this release.
