# Single-host cloud readiness

Before enabling hosted monitoring or scheduled maintenance, complete the [operations and recovery checklist](OPERATIONS.md).

For v1.19.11 use the [Oracle staging runbook](ORACLE_STAGING.md) for Compose deployment and acceptance checks. The standalone systemd setup below is an alternative.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

This deployment profile targets a Linux VM such as Oracle Cloud. It uses one API process, local Ollama and embedded Qdrant by default. Supabase stores account and chat data. See [optional Qdrant Cloud setup](QDRANT_CLOUD.md) for vector storage, migration, rollback and data boundaries. Use --vectors with the readiness command for an explicit cluster check.

## Choose the readiness profile

From v1.19.10.1 the checker reads DOCGEMS_PROFILE and defaults to development. The Qdrant namespace does not select a deployment profile. Use --profile for a one-time override. A passing offline check covers configuration only.

    python -m rag_training.cloud_check --database --vectors
    python -m rag_training.cloud_check --profile staging --database --vectors
    python -m rag_training.cloud_check --profile production --database --vectors

Development accepts https://localhost and https://127.0.0.1 for the application origin. The Supabase endpoint still requires HTTPS and a domain. APP_ENV=development skips Supabase checks. APP_ENV=supabase keeps the database checks. Missing encryption keys produce a development warning when neither key ring is configured. Incomplete or invalid keys fail.

Staging and production require an HTTPS domain and separate encryption keys. Missing SMTP produces a recommendation. An incomplete configured SMTP server fails validation. The checker does not send email or validate public DNS. The hosted service runs database and enabled Qdrant probes on startup. Embedded storage skips the remote probe.

## Check the proposed server

Install the package with the api and local extras. Run from the intended service working directory with the server environment loaded. Existing environment variables take precedence over a local .env. Run the first command for local checks only. The second additionally connects to the configured PostgreSQL instance using a read-only transaction.

    python -m rag_training.cloud_check
    python -m rag_training.cloud_check --database

Exit code zero means the requested checks passed. Output contains named booleans. It does not certify model availability, effective access policies, DNS, backups or capacity.

| Check | How to resolve a failure |
| --- | --- |
| supabase | Follow [account setup](ACCOUNTS.md). Set APP_ENV=supabase, HTTPS origins, publishable key and invitations. Remove conflicting static credentials and check plan values. |
| private_ai | Select private mode and a loopback Ollama endpoint. |
| database_tls | Use the dedicated docgems_app login, a hostname, sslmode=verify-full and a readable CA file. The offline check only parses configuration. |
| separate_keys | Provide disjoint document and database key rings as described in ACCOUNTS.md. Preserve old keys during rotation. This check does not encrypt existing files. |
| storage | Provide a writable .rag directory on persistent storage with at least 1 GiB free, including the accounts volume if separate. Avoid linked paths. Budget additional space for models, uploads, index rebuilds and backups. |
| organization_schema | Check connectivity, backend role membership, table privileges and row security on the eight organization tables through [015](migrations/015_commercial.sql). Run migrations separately as schema owner. |

## Stage a VM

1. Confirm VM architecture supports your Python packages and model runtime. Benchmark with representative uploads and simultaneous chats before selecting capacity. Use an encrypted persistent volume mounted at /var/lib/docgems. Create a dedicated unprivileged docgems user and group with access to that directory and its .rag subdirectory. Keep code and the virtual environment under /opt/docgems, owned by the operator.
2. Install from a checkout with `/opt/docgems/venv/bin/python -m pip install ".[api,local]"`. Configure local Ollama, pull the selected model and stage local embeddings. Keep Ollama and the API on loopback. Verify model inference as described in [Local models](LOCAL_MODELS.md).
3. Set up Supabase and migrations through 015. Use /etc/docgems/server.env as a root-only systemd environment file. Copy required settings from [.env.example](.env.example) with literal values. Avoid an additional .env in the working directory. Set DOCGEMS_ORIGIN to the public HTTPS origin and allow its /auth/callback URL in Supabase. For existing data, stop writes, back up and follow the offline encryption migration instructions before switching keys. The document migration includes shared libraries.
4. Install [docgems.service](deploy/docgems.service) under /etc/systemd/system. Check with `systemd-analyze verify /etc/systemd/system/docgems.service`, run `systemctl daemon-reload` and `systemctl start docgems`. Inspect the preflight in the service journal. Stop the service before troubleshooting repeated failures. The API checks the public HTTPS origin and trusts forwarded headers only from loopback. Use a dedicated VM without untrusted local users. After starting Caddy, use `curl -f https://docs.example.org/health` with your public hostname for process liveness. /ready checks the signed-in library and can fail for empty libraries.
5. Point a test DNS name at the VM. Replace docs.example.org in the [Caddy example](deploy/Caddyfile) with that host. Validate with `caddy validate --config /etc/caddy/Caddyfile` after installing it. Limit public application ingress to 80 and 443, restrict management access separately and keep callback queries out of logs. Start Caddy and verify HTTPS, sign-in and sign-out. Do not run the desktop launcher or a second worker against this storage.
6. Run the [organization checks](ORGANIZATIONS.md) with synthetic files, test quota enforcement and restart persistence, then test recovery on an isolated host. Enable the service at boot only after validation.

## Recovery

Stop writes and snapshot the entire .rag directory together with PostgreSQL. Store key backups separately and record the application version. Restore to an isolated VM with matching keys and database, verify counts, open a historical file and test that an outsider cannot retrieve a shared passage. For rollback, stop the new service and restore the previous application and consistent data snapshot before resuming writes. Never operate two writers against the same data.
