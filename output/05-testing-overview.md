# Testing overview

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

Run `python -m scripts.check_verification` to check unsupported answers and false abstentions.

Run `python -m scripts.compare_documents` to check field citations, file coverage and possible conflicts.

Use `python -m scripts.recall --check` to compare hybrid evidence recall. CI publishes hybrid-recall.json with the RAG quality artifact.

Verify automatic routing with fixed hardware fixtures and a local Ollama request. Check manual selection resets after submission at both browser widths.

The v1.20.5 local run discovered 310 tests and skipped 48. The separate Docker lab run passed 76 tests. These suites overlap, so do not add their counts. Check cloud readiness and shared access. Verify preference persistence, account isolation, export and key rotation before release.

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

**How isolation works.** `DatabaseTests.setUp` executes migrations 001 through 017 in order with an owner connection. Application connections assume `docgems_backend` via PostgreSQL connection options. Random UUIDs distinguish accounts. The OAuth code exchange is patched. Without the DSN these tests report skips, even when the rest of the suite passes.

---

## Test inventory by responsibility

| Area | Test modules | Checks |
| --- | --- | --- |
| Uploads and reports | `test_library.py`, `test_document_crypto.py` | Source fingerprints, timeline order, citations, PDF and Office content, spreadsheet formulas and encrypted versions |
| Accounts and teams | `test_accounts.py`, `test_auth.py` | Same-name exports across workspaces, notification preferences, Resend retries, membership and revocation |
| Search | `test_retrieval.py`, `test_hybrid.py`, `test_adaptive.py`, `test_vector_cloud.py` | Ranking, query scope, cloud selectors and retrieval fallback |
| Answer quality | `test_grounding.py`, `test_verification.py`, `test_answer_modes.py` | Quoted evidence, unsupported answers and abstentions |
| Background work | `test_storage_workers.py`, `test_operations.py` | Interrupted claims, retries, upload recovery, recycling and archive safeguards |
| Infrastructure | `test_service_profiles.py`, `test_oracle_staging.py`, `test_cloud_check.py` | Configuration, offline provisioning checks and service readiness |

### Reproduce the document review

Run `python -m scripts.check_productivity_ui` with Playwright and Chromium installed. The fixture uploads no private files. It opens local test documents, downloads three formats and checks a chart at 1280 and 390 pixels. The library suite reopens the exported files and inspects their contents.

Use the [Windows Docker lab](../DOCKER_LAB.md) for PostgreSQL and restore coverage. A mocked provider response cannot establish final email delivery. See [quality diagrams](11-testing-and-quality.md) for CI coverage.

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
