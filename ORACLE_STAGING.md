# Oracle Cloud staging for DocGems v1.19.11

Use a dedicated staging VM and synthetic data. This runbook starts with an existing VM. The scripts do not create billable resources or modify DNS, disks, firewall rules or production. Check the estimated cost in your tenancy before provisioning.

## Prepare the VM

1. Choose a Linux ARM64 or AMD64 host with room for the selected model. Point a dedicated staging DNS name at it. In OCI and on the host restrict SSH to the operator network, expose only HTTP and HTTPS for the app, and keep ports 8000 and 11434 private.
2. Attach a dedicated encrypted block volume. Confirm the device identity before mounting. Mount its filesystem persistently by UUID at /mnt/docgems. Verify with `findmnt /mnt/docgems`. Order Docker after this mount using a systemd Docker drop-in containing `[Unit]` and `RequiresMountsFor=/mnt/docgems` on separate lines. Reload systemd. Do not format an existing data disk.
3. Install Docker Engine with Compose v2, Caddy and Ollama as boot services. Configure Ollama for loopback only with OLLAMA_NO_CLOUD=1. Pull the configured model, for example `ollama pull qwen2.5:3b`. See [model setup](LOCAL_MODELS.md). Use one worker and no other DocGems service on the host.
4. Place a reviewed checkout on the host without local .env files, customer documents or .rag directories. Replace docs.example.org in deploy/Caddyfile with the staging hostname, install as /etc/caddy/Caddyfile on this dedicated host, validate with `caddy validate --config /etc/caddy/Caddyfile` and reload Caddy. Allow certificate issuance before testing.

## Configure a fresh staging environment

Follow [commercial configuration](COMMERCIAL_READINESS.md) and [cloud readiness](CLOUD_READINESS.md). Run host commands as an authorized operator from the checkout. For a fresh installation only, prepare the settings directory as root.

```sh
install -d -m 700 /etc/docgems/staging /etc/docgems/staging/secrets
test -e /etc/docgems/staging/server.env || install -m 600 deploy/hosted.env.example /etc/docgems/staging/server.env
touch /etc/docgems/staging/oracle
```

The oracle file selects the mounted staging directory for every staging Compose action. Never switch an existing installation from its named volume without an offline migration and backup. The installer creates /mnt/docgems/staging with UID 10001 and mode 0700. Keep it separate from production.

- Set DOCGEMS_ORIGIN to the exact public HTTPS origin without a trailing slash. Configure a staging Supabase project with Google sign-in, callback at that origin plus /auth/callback, migrations through 015, publishable key and two invited test accounts. No new SQL is required for this phase.
- Place the database connection string and separate key rings in secrets/database, secrets/document_keys and secrets/database_keys under that settings directory. Make each readable by container UID 10001 only. For Vault instead, configure the corresponding OCIDs and export DOCGEMS_USE_VAULT=yes for every command.
- Keep embedded storage or follow [Qdrant Cloud](QDRANT_CLOUD.md) with a dedicated staging namespace and credentials. For a file key use secrets/qdrant_api_key and export DOCGEMS_QDRANT_FILE=yes on every invocation. Never reuse a production collection.
- Use Private AI with OLLAMA_BASE_URL=http://127.0.0.1:11434 and set OLLAMA_MODEL to the installed tag. Match any managed model selection to this tag for validation.

## Deploy and test

```sh
sh deploy/oracle.sh install
sh deploy/oracle.sh verify
```

Install builds the image and runs staging readiness before starting it. Verify repeats readiness and probes the local Caddy certificate using public SNI, API health and an actual Ollama completion. A probe failure leaves the service available for diagnosis. Use `sh deploy/service.sh staging status` or `sh deploy/service.sh staging stop`. Use the oracle wrapper with upgrade for later builds or rollback for the previous image. Image rollback does not restore data.

From a separate workstation use a fresh test organization. Complete onboarding for both invited users. Make the first a member of the organization and keep the second outside it. Upload a plain text file containing “The staging lighthouse code is CORAL742.” to the shared library and wait for indexing. Obtain the X-DocGems-Workspace value from the documents request in the browser network panel. Copy only that identifier.

```sh
python -m pip install playwright
python -m playwright install chromium
python deploy/validate_staging.py https://stage.example.org org-REPLACE-WITH-UUID
```

Use the actual hostname and workspace. Complete Google sign-in in each window when prompted. The test checks public TLS, separate Supabase sessions, document count, retrieval, a cited answer, denial of all three operations for the outsider and sign-out. It sends synthetic questions and consumes staging quota. If Google blocks automated browsers, use the normal browser to check the same flows and record the automated test as blocked.

During a staging maintenance window, pause uploads and run on the VM.

```sh
sh deploy/oracle.sh recover
```

This writes a random marker as the application user, recreates the container, checks its identity changed and reads and removes the marker. Rerun the workstation test without reuploading. Reboot the staging VM during an approved window and repeat verify and the workstation test to confirm boot ordering. Record commit, architecture, UTC time and pass/fail for each step without session details or secrets. Stop rollout if any check fails. Do not treat local unit tests as live acceptance.
