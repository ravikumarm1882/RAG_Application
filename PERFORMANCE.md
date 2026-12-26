# Performance and stability in DocGems v1.19.7

**v1.19.10** [Qdrant Cloud is optional](QDRANT_CLOUD.md). Embedded storage remains the default. Verify isolation, migration, deletion and rollback with synthetic data before rollout.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

## Upgrade

1. Save work and let indexing finish. Fully close the previous launcher. A running launcher keeps its loaded Python modules.
2. In the application virtual environment run `python -m pip install -e ".[api]"`. Keep any other extras you use. The API now includes psycopg-pool.
3. Optionally apply [013_workspace_performance.sql](migrations/013_workspace_performance.sql) after migration 012. As the schema owner, run the whole file in the Supabase SQL Editor during a quiet period. Regular index builds block writes to conversations until the transaction ends. For a busy deployment, use CREATE INDEX CONCURRENTLY instead and submit each statement individually using an autocommit connection outside any transaction. These indexes support recent and archived workspace queries. The application works without them. Check available disk and database load first.
4. Start DocGems normally. No required .env change, data conversion or document reindex.

## Operating the service

The launcher probes the local HTTPS health endpoint and Ollama version endpoint every 15 seconds. These checks confirm reachability only. Check authenticated data access and model generation separately.

**Restart API** requests a graceful shutdown and starts a fresh server in the launcher process. Save work first. Local password sessions end and long requests may be cancelled. The web server allows 15 seconds to drain requests. The launcher waits up to 30 seconds for the server thread, reports progress, and prevents restart while the document indexing thread is running. If shutdown is pending, let work finish and retry. Check .rag/launcher.log locally. Do not share raw logs containing user data.

Restart leaves Ollama running. When an existing web server was reused, restart it from its original window. To pick up new code or environment variables, exit the launcher completely and start it again.

## Database connections

Each running Supabase API worker has a lazy pool of up to six PostgreSQL connections. Configure DOCGEMS_DB_POOL_SIZE from 0 to 32. Zero disables reuse and restores direct connections. Multiply the configured size by the number of workers and replicas, and leave capacity for administration, migrations and other clients. At most 32 borrowers wait for a connection. The checkout timeout is five seconds. Idle connections can be released after two minutes.

A checkout retains the existing key verification, transaction and authorization checks. Account and workspace scope use transaction-local settings. The tests check that a reused connection keeps neither scope after a successful transaction or a rollback. One-off scripts continue to use direct connections.

## Data loading

- The dashboard requests five recent conversations plus the scoped total. It polls job status during processing and refreshes on completion.
- History requests 25 entries at a time. Optional parameters for GET /v1/chats include page_size (1 to 100), offset, archived, since and newest. Paged results contain items and total. Omitting page_size preserves the list format. Encrypted text searches still scan matching scope before paging. Context lookup reads the last turn for each listed conversation.
- The document browser requests 25 rows at a time starting in v1.19.9.1. Search still reads the index. The compact listing skips catalog history for dashboard, upload and chat views.
- The in-memory metadata cache belongs to a single workspace store and generation. It contains counts and short summaries. Labels, source existence, sizes and timestamps are read fresh. Replacing or clearing an index invalidates metadata. The first listing after a restart must read the index again.

## Verification and benchmarks

Run these commands from the checkout with the API and test extras, Playwright and Chromium installed. Set DOCGEMS_TEST_DSN only to an isolated disposable PostgreSQL database for discovery.

```text
python -m unittest discover -s tests -v
python -m scripts.check_answer_ui
python -m scripts.check_workspace
python -m scripts.benchmark_workspace
python scripts/check_release.py
```

| Measurement | Proposed target | Local observation |
| --- | ---: | ---: |
| Dashboard | 1500 ms | 74 ms maximum |
| Navigation | 1000 ms | 176 ms maximum across recorded routes |
| Document list | 1000 ms | 66 ms browser maximum, 114 ms API median |
| Chat history | 1000 ms | 73 ms browser maximum |
| Keyword retrieval | 500 ms | 2.7 ms median, 13.6 ms first call |
| Idle API shutdown | 5000 ms | 148 ms |

Browser observations measure navigation until the expected element is visible at 390, 768 and 1280 pixel widths. The browser uses intercepted responses. The separate local HTTP benchmark uses 60 synthetic text files, fixed embeddings and ten repeated requests per operation. Repeated queries can hit warm caches. Shutdown measures the idle loopback API thread, excluding Ollama and desktop UI. The two benchmarks measure different paths and should not be added together.

These results do not establish production latency. Repeat with realistic account sizes and network conditions before changing pool capacity. No live Supabase, cloud inference or real stalled desktop shutdown was tested. CI saves timing data without enforcing machine-specific thresholds.
