# Qdrant Cloud · DocGems v1.19.10

Embedded Qdrant remains the default. Use this optional profile only after approving the remote processing of embeddings. The browser never needs a database key. No SQL migration is required for this feature. Existing Supabase deployments still need migrations through 015.

## What leaves the host

| Data | Destination |
| --- | --- |
| Document and search embeddings, opaque point IDs, a workspace-generation scope, collection name and request metadata | Configured Qdrant cluster |
| Original files, extracted text, filenames, page numbers, citation metadata, active manifests and caches | DocGems host for vector storage |
| Account, membership and saved chat data | Existing account database |
| Embedding and answer model inputs | Governed separately by the existing Private, Hybrid or Cloud AI setting |

Embeddings may reveal sensitive information. Even with Private AI, enabling remote storage sends vectors off the host. Keyword search uses local passage text. Hybrid retrieval combines local keyword matches with server-side vector search. A warm result cache may avoid a remote call. There is no automatic switch to a different database on failure.

A namespace is unique to one installation and environment. Do not share it with a staging clone. One collection per vector dimension is named PREFIX_passages_DIMENSION. DocGems applies generation and workspace filters to reads, counts and deletes. File selection uses opaque point IDs. These application controls do not restrict a person holding the cluster key. Use a dedicated cluster or credentials with access limited to the required collections where supported. Keep one API worker per storage root. Keep the local volume encrypted and backed up. Passage metadata on disk is readable by the service account.

## Configure a test environment

1. Start with a separate staging cluster or namespace. Use synthetic data first. Budget space for both the previous and incoming generations during replacement. Check cluster capacity, region, access policy and backup arrangements.
2. Copy the HTTPS endpoint and a database key from your cluster. Use the database endpoint ending in .cloud.qdrant.io with the port shown by the provider. Do not use a management key or a console URL. The integration needs collection inspection and creation, keyword payload index creation, point reads, writes, counts and filtered deletes.
3. Stop the API, desktop launcher, background indexers and CLI writers. Back up the entire .rag directory and database. Preserve encryption keys separately. In the service environment configure the settings below. Keep embedded selected until the migration is verified.

```dotenv
DOCGEMS_VECTOR_STORE=embedded
DOCGEMS_ALLOW_REMOTE_VECTORS=true
QDRANT_URL=https://replace-with-cluster.cloud.qdrant.io:6333
DOCGEMS_QDRANT_NAMESPACE=docgems_staging
DOCGEMS_QDRANT_TIMEOUT=10
```

Provide QDRANT_API_KEY only in the private server environment. For the desktop launcher and rag-training CLI use a private .env or process environment. With the service entry point and migration command you may instead use QDRANT_API_KEY_FILE or QDRANT_API_KEY_OCID. Use exactly one source. Restart after rotation. Keep the URL and namespace stable. Changing either changes the workspace binding. The timeout is per request, from 1 to 60 seconds.

## Move existing libraries

From v1.19.10.1 a missing passage count in a legacy embedded manifest is read directly from the collection. Preview leaves the original manifest unchanged.

Run from the data root with the correct installation environment. Probe performs an authenticated collection listing. It uploads nothing. A successful probe does not verify writes. The next two commands preview and then apply the move. Existing vectors are reused without re-embedding source files.

```powershell
.\.venv\Scripts\python.exe -m rag_training.vector_migrate probe
.\.venv\Scripts\python.exe -m rag_training.vector_migrate qdrant-cloud --all
.\.venv\Scripts\python.exe -m rag_training.vector_migrate qdrant-cloud --all --apply
```

For Linux use the environment's python executable. Replace --all with --path .rag/accounts/ACCOUNT_UUID to select one index. The automatic scan covers standard .rag/qdrant and qdrant-* directories, named tenants, account and organization roots and their workspaces. Run --path explicitly for custom indexes under .rag. Confirm the directory count. A new empty installation has no indexes to move.

Each library is switched separately after comparing every payload and vector. If interrupted, keep all writers stopped and repeat the same command. Already migrated libraries are skipped. Reconcile any cleanup_pending result before removal of credentials. Avoid mixed backends when restarting. After migration, set DOCGEMS_VECTOR_STORE=qdrant-cloud and restart. An incompatible manifest blocks access rather than exposing a different collection.

For Compose, install the new image before using its migration command. Put the key in the profile secrets directory as qdrant_api_key and export DOCGEMS_QDRANT_FILE=yes for every service command, or use OCI Vault. Keep the same Compose project, volume and profile. Example with a staged image and stopped API:

```sh
sh deploy/service.sh staging stop
sh deploy/service.sh staging vectors probe
sh deploy/service.sh staging vectors qdrant-cloud --all
sh deploy/service.sh staging vectors qdrant-cloud --all --apply
```

Set the new backend in server.env, then run the staging upgrade. Image rollback alone cannot change index storage.

## Verify and monitor

- Dashboard → Check services shows the vector backend and active index readiness. An empty library is not ready. The cloud readiness command accepts --vectors for an explicit connection check when using directly provided credentials. For mounted secrets use the migration probe.
- Upload different text under the same filename in two test organizations. Check search, matching passages, citations, per-file selection and member removal. Restart and repeat. Test a changed upload and deletion. Inspect usage and capacity before enabling commercial traffic.
- The CLI index, ask, migrate-index and normal evaluation paths follow the setting. Offline document benchmarks remain local. Python callers can use `from rag_training.vector_cloud import bind` and `rag = bind(RAGPipeline(...))` after loading the server environment. Injected pipelines stay under the caller's control.

## Delete, recover and roll back

Each new generation has a different opaque scope. Replacing an index retires the previous scope. Clearing the last file removes its vectors. Account cleanup and the offline organization purge remove associated scopes before discarding local data. Collection containers may remain empty. Provider backups and retention are managed separately.

After an outage, stop writers and run the following with the original endpoint, namespace and credentials. Cleanup uses local generation records and never deletes an entire shared collection. Keep those records until cleanup succeeds.

```sh
python -m rag_training.vector_migrate cleanup --all
python -m rag_training.vector_migrate cleanup --all --apply
```

For rollback while the cluster is available, stop services, back up current data, then run:

```sh
python -m rag_training.vector_migrate embedded --all
python -m rag_training.vector_migrate embedded --all --apply
python -m rag_training.vector_migrate cleanup --all --apply
```

Verify no pending cleanup. Set DOCGEMS_VECTOR_STORE=embedded, disable remote consent, remove the key and restart. If the cluster is lost, restore a consistent pre-migration snapshot or recover the remote data first. Local manifests alone cannot recreate missing vectors. Never run cleanup from an old backup against a live cluster. Restore tests must use isolated resources.
