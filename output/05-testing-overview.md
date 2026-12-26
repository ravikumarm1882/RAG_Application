# Testing overview

Run `python -m scripts.check_verification` to check unsupported answers and false abstentions.

Run `python -m scripts.compare_documents` to check field citations, file coverage and possible conflicts.

Use `python -m scripts.recall --check` to compare hybrid evidence recall. CI publishes hybrid-recall.json with the RAG quality artifact.

Verify automatic routing with fixed hardware fixtures and a local Ollama request. Check manual selection resets after submission at both browser widths.

Python unittest discovery includes 261 tests in v1.19.7. Of these, 39 require an isolated PostgreSQL instance. Verify preference persistence, account isolation, export and key rotation before release.

## Run locally

Use the project root and an activated environment. No live Google, Gemini or Groq credentials are needed for these tests.

```powershell
python -m pip install -e ".[api,test,evaluation]"
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p "test_graph.py" -v
python -m unittest discover -s tests -p "test_launcher.py" -v
```

### Enable the database cases

1. Start a **disposable, isolated PostgreSQL 17** instance as in CI. Create an empty database. The test owner must be able to create the schema and group role and assume the backend role. Do not use the application database or a shared Supabase project.
2. Set `DOCGEMS_TEST_DSN` in the test process environment before discovery. Substitute the temporary port and credentials. Keep real values out of source control and shell history.
3. Run the account module first. Remove the variable when done and discard the test instance. The tests execute migrations and can leave database objects and fixtures.

```powershell
$env:DOCGEMS_TEST_DSN = "postgresql://<user>:<password>@127.0.0.1:<port>/<db>"
python -m unittest discover -s tests -p "test_accounts.py" -v
python -m unittest discover -s tests -v
Remove-Item Env:DOCGEMS_TEST_DSN
```

**How isolation works.** `DatabaseTests.setUp` executes migrations 001 through 011 in order with an owner connection. Application connections assume `docgems_backend` via PostgreSQL connection options. Random UUIDs distinguish accounts. The OAuth code exchange is patched. Without the DSN these tests report skips, even when the rest of the suite passes.

---

## Test inventory by responsibility

| Module | Tests | Representative checks |
| --- | ---: | --- |
| `test_accounts.py` | 49 | Identity, isolation, privacy, quotas and workspace chats |
| `test_comparison.py` | 8 | Conflict checks, source coverage and isolation |
| `test_customization.py` | 6 | Subject-specific prices, conflicting sources, deadlines and style isolation |
| `test_adaptive.py` | 8 | Literal boundaries, scope, stable ranking, limits and mode isolation |
| `test_answer_modes.py` | 11 | Depth, ranking, file scope, conversational questions, excerpt fallback and strict validation |
| `test_api.py` | 11 | Tenant access, invalid requests, admission limits, recovery and redacted failures |
| `test_auth.py` | 8 | Browser credentials, password history and session isolation |
| `test_document_crypto.py` | 4 | Rotation, tampering, migration recovery and workspace isolation |
| `test_library.py` | 19 | Uploads, extraction, file handling, previews, versions and analysis |
| `test_launcher.py` | 6 | Local URLs, reuse, startup rollback, readiness and shutdown |
| `test_chunking.py` | 4 | Passage splitting and source locations |
| `test_incremental.py` | 7 | Reuse of indexed content and safe updates |
| `test_retrieval.py` | 6 | Retrieval and answer evidence |
| `test_hybrid.py` | 4 | Lexical and dense result fusion |
| `test_ranking.py` | 7 | Candidate ranking, reranking and diversity |
| `test_graph.py` | 14 | Links, scope, cycles, planner behavior, required bridge citations and unsupported groups |
| `test_corrective.py` | 9 | Evidence review and corrective search decisions |
| `test_verification.py` | 8 | Evidence checks and isolated reasons |
| `test_grounding.py` | 11 | Context, numeric evidence, claim and citation checks |
| `test_local_ai.py` | 10 | Private model policy and local Ollama request formatting |
| `test_routing.py` | 9 | Resource limits, task selection, overrides, cancellation and retries |
| `test_model_management.py` | 4 | Inventory, approved digests, capabilities and staged embedding changes |
| `test_runtime.py` | 8 | Retry timing, circuit recovery, deadlines, cancellation, caches and trace privacy |
| `test_evaluation.py` | 7 | Dataset handling, answer and retrieval metrics |
| `test_release_tags.py` | 1 | Stable version filtering and numeric maintenance tag ordering |
| `test_quality.py` | 6 | Report aggregation, dashboard and threshold gates |

---

## Evaluation and end-to-end checks

### Reproduce the automatic quality gate

```powershell
python -m rag_training.local_eval
python scripts/check_auto.py
```

The first command caches pinned MiniLM and NLI assets in `.rag/models`. The second uses temporary indexes and extractive answers. It isolates the tracked observatory sample and evaluates policy, robustness, accuracy, linked questions and multi-line coverage. See `quality/auto.json` for limits and `.rag/auto/quality.json` for results.

**Interpret scores separately.** Retrieval line recall measures whether required lines were retrieved. Citation line recall measures whether accepted answers cited them. Reference entailment uses an automated judge. False answers and false refusals measure opposite errors. The historical standard benchmark and the application's automatic strategy are separate comparisons. See `EVALUATION.md` for known limits.

### Inspect an individual run

```powershell
rag-training evaluate --offline-docs datasets/linked/docs --answers `
  --mode hybrid --strategy auto --k 3 --dataset datasets/linked/questions.jsonl
rag-training dashboard
rag-training quality
```

Review `results.json`, `summary.csv` and `dashboard.html` under `.rag/evaluations`. The default quality command uses `rag_training/thresholds.json`. CI separately compares three configurations with `quality/baseline.json` using `quality/ci.json`. A single configuration cannot substitute for that complete baseline.

### Live verification

- With Ollama running and a vision model configured, run `python scripts/check_vision.py`. It sends a generated PNG and PDF page 2 through TestClient with a temporary library, fixture embeddings and real local image inference. Verify March 100 and April 200, the file, page and source fingerprint.
- The checked-in tests do not automate a real browser's Google consent flow. In a test project, sign in as two users, upload an innocuous file to one workspace, check the citation, switch accounts and confirm that the file and chats are absent. Verify logout and the launcher's stop controls separately.

**Automation.** `.github/workflows/rag-quality.yml` runs Python 3.13 with a PostgreSQL service. It checks release metadata, synthetic HNSW recall, tests, offline benchmarks and quality limits, and retains the `rag-quality` artifact for 14 days. Reports can include source text. Keep private corpora out of shared artifacts.
