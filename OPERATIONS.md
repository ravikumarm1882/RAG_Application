# Monitoring, alerts and disaster recovery

See [document operations](DOCUMENT_OPERATIONS.md) for worker monitoring, lifecycle scheduling and required stops before backup or recovery.

## Super admin guide

Sign in with Google on the hosted application. Open **Admin portal → Operations**. Refresh to load current readings. A new Google sign-in within 15 minutes is required for changes. Ordinary users and organization or platform administrators cannot view this dashboard. Operations records changes in the administrative audit log.

- Enable DOCGEMS_MONITORING=true on the server and restart the single worker. Every minute it checks PostgreSQL, the remote vector service when configured, local model availability in Private AI, recent indexing failures, and CPU, memory and disk usage as visible to the process. On Docker Desktop these describe the Linux VM. Model availability does not measure answer quality. Use an independent external health check on /health for process and host outages.
- Warning and critical percentages default to 80 and 95. A critical alert also fires for a failed service check, five server errors in five minutes or a failed or overdue enabled backup. The default maximum age is 30 hours. A failed latest indexing job remains visible until superseded or the service restarts.
- Request p95 covers time until the API returns response headers for /v1 requests. The default warning threshold is 30 seconds after five samples. Search, ranking, generation and first-token metrics are recorded when the pipeline emits them. Recent latency samples are capped at 512 per metric and reset at restart. No query or document text is collected.
- Acknowledge an alert to indicate review. Severity changes reopen it. Recovery clears it. The last 100 transitions persist under .rag/operations. For email, set DOCGEMS_ALERT_TO and configure DOCGEMS_SMTP_HOST, DOCGEMS_SMTP_PORT (TLS, default 465), DOCGEMS_SMTP_FROM and optional credentials. A failed email batch retries next sample with the latest state per signal. Test with a controlled threshold change and restore the original threshold after receiving the recovery message.
- Request backup queues one maintenance job. The API pauses while the operator worker takes a consistent copy. Coordinate downtime with users. The panel shows the last 30 attempts, verified archive size and offsite status. Investigate a missing result in cron logs. Requesting a backup does not install the worker.

## Single-host backup setup

Use the [hosted Compose service](COMMERCIAL_READINESS.md). Stop other writers, including offline maintenance, before backup. Do not run the desktop launcher on this storage. No SQL migration is required for this phase.

1. Prepare a dedicated encrypted filesystem with space for an uncompressed database dump, vector snapshots, a full uncompressed archive, the encrypted output and retained backups. Set /var/backups/docgems/staging to UID 10001 and mode 0700. Place it outside application storage. Use staging or production consistently in paths and commands.
2. Under /etc/docgems/staging/secrets provide backup_key containing a new standard Base64 encoded 32-byte random key and backup_dsn containing a direct or session PostgreSQL connection string with explicit dbname and sslmode=verify-full (mount a trusted CA if needed). Use a separately controlled backup account with full read access to the docgems schema including rows protected by RLS. The runtime role is insufficient. Use PostgreSQL 17 or earlier compatible servers. Keep both files readable only by the operator and UID 10001. Never put these values in server.env or the repository. Keep independent, tested copies of the backup key, document and database key rings, model versions and identity-provider configuration.
3. Set DOCGEMS_BACKUPS=true and DOCGEMS_MONITORING=true in server.env. DOCGEMS_BACKUP_KEEP controls local retention (1–365 archives, default 7). For Qdrant Cloud use a dedicated DocGems namespace and grant snapshot create, download and delete for its collections. A new temporary snapshot is deleted after each download. Inspect the cluster for leftovers after interruption.
4. Optional OCI Object Storage uses an instance principal. Configure DOCGEMS_BACKUP_BUCKET in server.env and export DOCGEMS_BACKUP_OCI=yes during build, deployment and cron runs. Grant access to the dedicated private bucket for namespace lookup, object creation, multipart upload and metadata verification. Set an independent bucket lifecycle and retention policy. Local pruning never deletes objects. Test upload and download on staging. Without this option the backup stays local.
5. Rebuild and start using the existing deployment procedure, preserving Vault and Qdrant options. From the reviewed, operator-owned checkout run `sh deploy/service.sh staging backup`. The script locks the job, stops the API, mounts the extra secrets only in a temporary worker and attempts to restart the API even on failure. Check status and /health afterwards. If the host loses power or the worker is killed, confirm no writer or worker is running before recovery. Review temporary plaintext directories on the encrypted filesystem after an abrupt shutdown.
6. After a successful rehearsal, adapt [the cron example](deploy/docgems-backup.cron) to the operator-owned checkout path, server timezone, deployment flags and maintenance schedule. Install as /etc/cron.d/docgems-backup, root-owned mode 0644. Set up cron failure delivery and protect and rotate the log. The example backs up daily at 02:10 and polls queued requests every five minutes. Disable the request poll when the service is intentionally stopped. Test request handling and external uptime notifications before relying on automation.

## What the archive protects

A custom PostgreSQL dump includes the docgems schema and excludes active session rows. The worker bundles regular files from .rag including personal and organization documents and embedded indexes. It omits operations state and the downloadable models directory. Dedicated Qdrant collections matching the deployment namespace and dimensional suffix are snapshotted. Supabase Auth, roles, configuration, SMTP, external files, bucket policies and encryption key custody are separate responsibilities.

Each .dgb archive uses authenticated AES-256-GCM chunks, random nonces, an archive identifier, chunk ordering and a required final marker. Publication follows a full authentication pass. Local pruning follows successful verification and any requested upload. Object metadata length is checked on upload. Periodically download and authenticate the remote object as well. Archives may retain previously deleted personal data. Apply retention policies and reconcile deletions before allowing access to restored data.

## Safe recovery

Run the [disposable Docker rehearsal](DOCKER_LAB.md) with synthetic data first. Recover real data only on a trusted, isolated host without outbound access. A PostgreSQL dump can run SQL as the restore operator. Only open trusted archives. Use protected scratch space, including TMPDIR. No restore endpoint is exposed to browsers.

Set DOCGEMS_BACKUP_KEY_FILE to a protected file path. With the matching release, API dependencies and PostgreSQL 17 tools installed, run

```sh
python -m rag_training.recovery preview --archive /restore/input.dgb
python -m rag_training.recovery restore --archive /restore/input.dgb --target /restore/new
```

Preview authenticates and extracts into temporary storage, checks the manifest and reports counts. For restore, set DOCGEMS_RESTORE_DSN in the recovery process environment to a fresh local database on 127.0.0.1 named docgems_restore_<identifier>. Create the docgems_backend NOLOGIN role and any other referenced roles beforehand. The destination directory must not exist. For cloud snapshots start an empty compatible local Qdrant server on 127.0.0.1, port 6333 or DOCGEMS_RESTORE_PORT. Never point it at a tunnel to production. On failure quarantine the partial directory and disposable services and retry with fresh targets.

Verify counts, file decryption, organization membership, outsider denial and retrieval with known fixtures. Sessions must be empty. Remote indexes are bound to their original endpoint, namespace and relative workspace path. The synthetic drill redirects only the test transport. Do not switch a real deployment to another endpoint by editing remote.json. Use an approved reindex or migration procedure. Reconcile deletion records and rotate credentials where necessary. Record actual backup age and recovery duration. Production promotion is a separate operator decision.
