# Deployment, cloud infrastructure, and Docker

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

## Deployment topology

```mermaid
flowchart LR
    INTERNET[Internet] --> CADDY[Caddy / HTTPS]
    CADDY --> API[DocGems API container or systemd process]
    API --> OLL[Loopback Ollama]
    API --> PG[(Supabase PostgreSQL)]
    API --> LOCAL[(Embedded Qdrant / .rag)]
    API --> CLOUD[(Optional Qdrant Cloud)]
    API --> OCI[Optional OCI Object Storage]
    API --> SMTP[Optional SMTP]
    API --> VAULT[Optional OCI Vault]

    subgraph Host
        API
        OLL
        LOCAL
    end
```

## Docker image

```mermaid
flowchart TD
    BASE[python:3.12-slim-bookworm] --> DEPS[APT libraries + PostgreSQL tools]
    PG[postgres:17-bookworm] --> PGT[Copy pg_dump / pg_restore]
    PGT --> DEPS
    DEPS --> COPY[Copy pyproject, requirements, rag_training]
    COPY --> PIP[Install selected extras]
    PIP --> USER[UID 10001 docgems]
    USER --> HEALTH[Healthcheck / server probe]
    HEALTH --> ENTRY[python -m rag_training.server]
```

The Dockerfile:

- Builds from Python 3.12 slim.
- Adds PostgreSQL 17 client tools for backup/restore.
- Installs `api,local` extras by default.
- Runs as unprivileged UID 10001.
- Uses a read-only application filesystem in Compose.
- Provides a health probe through `rag_training.server`.

## Compose profiles

| File | Purpose |
| --- | --- |
| `compose.yaml` | Main API service, host network, persistent volume, read-only root, dropped capabilities |
| `compose.oracle.yaml` | Bind-mount `/mnt/docgems/staging` for Oracle staging |
| `compose.qdrant.yaml` | Mount Qdrant API key secret and configure file-based key loading |
| `compose.secrets.yaml` | Additional secret mount profile |
| `compose.lab.yaml` | Disposable PostgreSQL, Qdrant, API, and test containers with no external network |

## Windows Docker lab

```mermaid
sequenceDiagram
    participant User
    participant Lab as DocGems-Lab.ps1
    participant PG as PostgreSQL 17
    participant QD as Qdrant
    participant API as DocGems image
    participant Test as Check container

    User->>Lab: start
    Lab->>API: Build current checkout
    Lab->>PG: Start tmpfs database
    Lab->>QD: Start tmpfs vector server
    Lab->>API: Start loopback-only API
    User->>Lab: test
    Lab->>Test: Run account, operation, vector, recovery checks
    Test-->>Lab: PASS / diagnostics
    Lab-->>User: PASSED / failure
```

The lab has no published ports or external network interface. It uses synthetic data and tmpfs; stopping the containers discards their data.

## Hosted single-host flow

```mermaid
flowchart TD
    PRE[Prepare VM + persistent volume] --> ENV[Configure server.env + secret files]
    ENV --> CHECK[cloud_check profile]
    CHECK --> BUILD[Build Docker image]
    BUILD --> START[Start Compose / systemd]
    START --> CADDY[Caddy HTTPS]
    CADDY --> ACCEPT[Supabase sign-in + shared access + Ollama]
    ACCEPT --> MON[Monitoring and alerts]
    MON --> BACKUP[Coordinated encrypted backup]
    BACKUP --> RESTORE[Isolated restore rehearsal]
```

## Oracle staging acceptance

| Stage | Check |
| --- | --- |
| VM | ARM64 or AMD64, persistent encrypted block volume, loopback Ollama |
| DNS/TLS | Dedicated staging hostname, Caddy, public certificate |
| Secrets | Database URL, document keys, database keys, optional Vault/Qdrant key |
| Deployment | `deploy/oracle.sh install` and `verify` |
| Accounts | Two invited users, organization member and outsider |
| Data | Synthetic file, indexing, retrieval, cited answer |
| Isolation | Outsider denied retrieval and document operations |
| Recovery | Container recreate, reboot, and repeat acceptance |

## Monitoring and recovery

```mermaid
flowchart LR
    SAMPLE[Minute sampler] --> PG[PostgreSQL]
    SAMPLE --> QD[Qdrant]
    SAMPLE --> MODEL[Local model]
    SAMPLE --> JOB[Index failures]
    SAMPLE --> RES[CPU / RAM / disk]
    SAMPLE --> LAT[API p95 / pipeline timings]
    PG --> ALERT[Warning / critical state]
    QD --> ALERT
    MODEL --> ALERT
    JOB --> ALERT
    RES --> ALERT
    LAT --> ALERT
    ALERT --> SMTP[Optional email]
    ALERT --> HISTORY[Operations history]
    ALERT --> BACKUP[Coordinated archive]
    BACKUP --> VERIFY[Authenticate + verify]
    VERIFY --> RESTORE[Isolated restore]
```

## Upgrade a hosted deployment

1. Back up the database and volume. Check which [migrations](04-supabase-postgres-auth-setup.md) are already applied. Use 016 for persistent indexing and 017 for the inbox.
2. Rebuild the API image to include ReportLab. Run the [export checks](11-testing-and-quality.md) with synthetic documents. The productivity features need no extra service credentials.
3. Start with local document storage and business email disabled. Check the [worker settings](../DOCUMENT_OPERATIONS.md) before enabling a separate worker service. Stop dedicated workers for coordinated backups.
4. For Resend, use a verified sender and a single key source. With file secrets set `DOCGEMS_RESEND_FILE=yes` for the service wrapper and mount `resend_api_key` through `compose.resend.yaml`. See [delivery setup](../NOTIFICATIONS.md).
5. Verify actual staging permissions, delivery and restore separately. A successful container build establishes compatibility only.

## Deployment safety rules

- One writer per storage root; do not run the desktop launcher and hosted service against the same volume.
- Keep PostgreSQL, `.rag`, and vector snapshots consistent in the same backup window.
- Preserve encryption key rings separately from the archive.
- Never expose the restore endpoint to browsers.
- Test Caddy, DNS, Supabase callbacks, SSH restrictions, and public ingress separately.
- An image rollback does not restore data or change vector backend state.
- Live OCI, SMTP, Qdrant Cloud, hosted restore, and Oracle staging acceptance remain pending where the roadmap says so.
