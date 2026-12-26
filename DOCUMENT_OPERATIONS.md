# Document storage and processing

These five v1.19.12 subphases are opt-in. Existing deployments keep local storage, immediate deletion and the previous indexer until an operator changes configuration. Keep separate staging and production keys, databases, buckets, vector namespaces and volumes.

## 1. Encrypted documents and Oracle Object Storage

Back up the database, vectors and volume. Stop writes. Follow the [encryption guide](ACCOUNTS.md#document-encryption-in-v1173) before enabling DOCGEMS_DOCUMENT_KEYS on existing files. Keep previous keys until all retained versions, trash, pending work and recovery archives have been tested. Protect the volume separately. Filenames and index passages can be readable there.

Hosted OCI deployments need the OCI SDK. Set DOCGEMS_DOCUMENT_OCI=yes in the environment of deploy/service.sh when building. Give the instance principal list, read, create, overwrite and delete permissions limited to a private, dedicated document bucket. Permit tier updates only when required. Configure DOCGEMS_DOCUMENT_STORE=oci, DOCGEMS_DOCUMENT_BUCKET and a unique lowercase DOCGEMS_OBJECT_PREFIX of 3–49 characters. Never use the backup bucket. Use separate prefixes even for a temporary restore.

Each managed upload, replacement or workspace import verifies an encrypted object before publishing. Object keys contain a hashed library identifier and ciphertext digest. Downloads check the remote digest and authenticate the document. Local encrypted files remain authoritative for parsing, previews, index reconstruction and coordinated backup. Keep enough local disk for active documents, history, staging and recycle copies. A replica alone cannot rebuild the catalog.

For existing data keep user traffic blocked until migration and a download test succeed. Use the same deployment environment flags as installation.

    sh deploy/service.sh staging lifecycle
    sh deploy/service.sh staging lifecycle --apply --migrate
    sh deploy/service.sh staging lifecycle

Check missing_objects is zero. Migration writes and reads every copy, including retained versions. It can be repeated. Disable expiry and tier changes during initial migration. Roll back by restoring local mode with the same keys and volume. Retain the bucket until recovery has been verified.

## 2. Durable indexing

Apply [migration 016](migrations/016_document_jobs.sql) as schema owner after 015 for hosted deployments. Enable DOCGEMS_JOB_QUEUE=true and restart. PostgreSQL holds scheduling data. Encrypted manifests and staged files live on the same persistent volume as documents. Development uses SQLite in .rag/operations and the configured documents folder. Use one application directory per installation. Local encryption is optional.

DOCGEMS_INDEX_WORKERS defaults to 2. Start small because each active owner may load a separate model. Set 1–16 for in-process processing. For a dedicated hosted service set the web count to 0 and supervise the following foreground command on the same host and volume.

    DOCGEMS_WORKER_COUNT=2 sh deploy/service.sh staging worker

Stop dedicated processes before backups, lifecycle maintenance, vector maintenance, upgrades or rollback. The service wrapper uses a shared lock for dedicated workers and an exclusive lock for backup and lifecycle. Use in-process workers for unattended backup schedules unless your supervisor coordinates these stops. Avoid multiple hosts with separate disks. Drain jobs before changing keys, workspace roots or queue mode.

## 3. Upload recovery and control

Open Documents, choose files and select Upload and index. Progress shows approximate file and transfer percentages and estimated time. For single files over 4 MiB with the queue enabled and Web Crypto available, reselect the exact same file to resume. Each account has one incomplete transfer per workspace. Starting another replaces its partial data. Final assembly validates the full SHA-256 and normal file and quota checks. Batch transfers restart as a whole.

Open Processing history and recycle bin to review jobs and retry or cancel waiting work. A running mutation finishes under an exclusive owner lock. In Operations a super admin can prioritize jobs within an owner or retry and cancel individual jobs. Each claim rechecks access and conflicts. The scheduler favors owners least recently served. DOCGEMS_QUEUE_CAPACITY defaults to 32 outstanding jobs per owner including dead letters. DOCGEMS_JOB_ATTEMPTS defaults to 4 including the first try. Transient errors back off with jitter up to 15 minutes. A claim with no update for two minutes can be reclaimed. Terminal history is pruned after 30 days except dead letters. Resolve or cancel those manually. Inspect storage and reindex after an interruption during publication.

## 4. Lifecycle maintenance

| Setting | Effect when positive |
| --- | --- |
| DOCGEMS_TRASH_DAYS | Keep the latest deleted copy for this many days. Earlier versions are discarded. Recycled bytes count toward quota. |
| DOCGEMS_EXPIRE_DAYS | Move files older than this many days by file modification time into trash, then update the index. Requires trash retention. |
| DOCGEMS_ARCHIVE_DAYS | Move older Standard replicas into Infrequent Access by object creation age. Review costs and bucket support first. |

Zero disables each policy. These are age rules, independent of query activity. In Documents restore to the original unused path or permanently remove the local recycled copy. Cloud reclamation is deferred. Protect backup copies according to their own retention policy.

Schedule the hosted lifecycle wrapper during a maintenance window. It stops the running API and restarts it on exit. Preview first, then schedule only the approved flags, for example with a daily system timer.

    sh deploy/service.sh staging lifecycle
    sh deploy/service.sh staging lifecycle --apply
    sh deploy/service.sh staging lifecycle --apply --prune

Apply processes expiry, retention, tier changes and abandoned parts older than a day. Active and dead-letter job folders are preserved. Prune additionally deletes unreferenced objects at least a day old only within recognized library scopes after verifying all live replicas. Unknown scopes require operator review. Never apply blanket bucket expiry to live documents. Reconcile bucket versions, legal holds and independent backups separately.

Review unindexed files, orphan index sources and unmatched Qdrant points. These are investigation counts. Retired generations or other indexes may explain unmatched points. Use the existing vector maintenance procedure after review. The Operations dashboard projects 30 days of logical document storage from applied samples at least one hour apart. This excludes transient work, vector sizes and backup storage.

## 5. Validation and recovery

Run the [Docker lab](DOCKER_LAB.md) and python -m scripts.benchmark_jobs. The benchmark times synthetic SQLite claims and completions only. The restore drill verifies encrypted originals, queued metadata and staged ciphertext, isolated PostgreSQL membership and tenant-specific Qdrant retrieval. Follow [recovery instructions](OPERATIONS.md). Restore with workers and user traffic disabled. Check credentials, review pending jobs, migrate the recovered local documents into an isolated bucket prefix and verify downloads before resuming.

Before commercial rollout, verify instance-principal permissions and denial cases, restore under separate keys and prefixes, measure indexing latency and concurrency on the target VM, test notifications and confirm lifecycle costs. The offline OCI test double does not validate a live tenancy.
