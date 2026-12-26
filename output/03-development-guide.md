# Development guide

[Guide index](06-visual-index.md) · [Release history](../CHANGELOG.md)

Run `python -m scripts.check_verification` for the labeled evidence checks. See ANSWER_VERIFICATION.md.

See MULTI_DOCUMENT.md for comparison API examples, upload scope and limits. Run `python -m scripts.compare_documents` to check source coverage and conflict detection.

After caching local evaluation models, run `python -m scripts.recall --check` to compare hybrid search rankings. See ADVANCED_RETRIEVAL.md for the benchmark design.

Use Admin > Local models to enable routing after approving completion models. Review MODEL_ROUTING.md before choosing task preferences. Test on representative hardware. No new environment setting is required.

## First run on Windows

For signed-in preferences, use Private AI with Supabase migrations through 017. See SIGN_IN_AUDIT.md for alerts and exports. See WORKSPACE_PREFERENCES.md for inheritance and ACCESSIBILITY.md for display controls. See LOCAL_MODELS.md for approvals and SESSION_MANAGEMENT.md for sign-out. Run python -m scripts.check_answer_ui with Playwright and Chromium to verify the reader.

Use a fresh clone for this walkthrough. Run commands from the repository root. The package declares Python 3.10 or later. CI uses Python 3.13. Use Git, pip, PowerShell, a browser and network access for dependencies and model downloads. The desktop launcher also needs Tk, pythonw and trusted localhost certificates. A development-only HTTP session does not require these certificates or a Google account.

### 1. Create the environment

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[api,local,test,evaluation]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m rag_training.install_model bge-small-en-v1.5
```

The editable install exposes `rag-training`. Without activation use `.\.venv\Scripts\python.exe` for Python commands and `python -m rag_training` in place of the console command. Keep any existing `.env` intact. For this walkthrough use development mode with no static keys or browser users, private AI and no external AI.

### 2. Prepare Ollama for private answers

Install Ollama on PATH or place the portable Windows binary at `.rag/ollama/ollama.exe`. In a separate terminal run `.\Start-DocGemsOllama.ps1` if the service is stopped. It starts only Ollama, disables its cloud mode, binds loopback port 11434 and limits parallel generation to one. Configure an independently managed service separately.

```powershell
$ollama = if (Test-Path .rag\ollama\ollama.exe) {
    ".\.rag\ollama\ollama.exe"
} else { "ollama" }
& $ollama pull qwen2.5:3b
& $ollama list
```

For optional vision, pull `qwen3-vl:2b` using the same executable and set `OLLAMA_VISION_MODEL=qwen3-vl:2b`. The text model stays unchanged. Restart the API after configuration changes.

---

## Start and verify the application

### 3. Use isolated sample data

Review the input directory before indexing. In development, `docs/` is the default source and can include untracked personal files. Use a new sample folder and point both the CLI and the development server to it. The default index is shared, so use this sequence on a fresh checkout.

```powershell
New-Item -Type Directory -Force .rag\demo | Out-Null
Copy-Item docs\observatory.md .rag\demo\
$env:RAG_DOCS_DIR = ".rag/demo"
rag-training index .rag/demo
rag-training ask "When are invoices due?" --strategy auto --json
```

### 4. Run one server

```powershell
python -m uvicorn rag_training.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Open `http://127.0.0.1:8000` for this development configuration. In another terminal, `Invoke-RestMethod http://127.0.0.1:8000/health` should return status `ok`. Check `/ready` for the selected index, then retrieve passages and ask the same question. The health probe alone does not check provider inference. Use Ctrl+C to stop the manual server.

### Local HTTPS alternative

For an already configured Windows installation, put the trusted certificate and private key at `.rag/certs/localhost.pem` and `.rag/certs/localhost-key.pem`. Double-click `Start DocGems.cmd`. It launches `scripts/launch_docgems.py`, reuses local services when possible and opens the configured HTTPS origin after the health check. Keep the window minimized.

- **Stop both** stops a launcher-owned server and Ollama. Stopping a pre-existing portable Ollama requires confirmation. Independent services may need their original controls.
- **Close launcher** stops services it started. A previously running DocGems API stays under its original owner. Inspect `.rag/launcher.log` for startup errors.

> **Existing Google installations.** Do not switch to the development example. Follow guide 04 and open exactly `DOCGEMS_ORIGIN`. A routine restart needs neither a reinstall nor another migration.

---

## Environment reference / access and files

The CLI and API read `.env` from the working directory. Existing process variables take precedence. `.env.example` is a template, including commented alternatives. Keep secrets out of Git. For optional document encryption, stop the API and follow the migration and rotation steps in ACCOUNTS.md.

| Variable | Default or condition |
| --- | --- |
| `APP_ENV` | Explicitly choose `development`, `api`, `production` or `supabase`. If absent, browser users imply production, static credentials imply API, otherwise development. |
| `AUTH_ENABLED` | Leave unset or true for authenticated modes. False is rejected there. A key or true flag in development selects API access and requires valid credentials. |
| `RAG_API_KEY` | One bearer secret for the default index. Use 32 to 256 printable non-space ASCII characters. |
| `RAG_TENANTS` | Alternative JSON map from lowercase tenant names to distinct keys. Each uses `.rag/tenants/<name>`. API and production require exactly one key configuration. |
| `RAG_USERS` | Required only in production. JSON user map with a tenant and a salted password hash. HTTPS is mandatory. Google mode rejects static credentials. |
| `RAG_DOCS_DIR` | Code-supported development library override, default `docs`. The CLI index command takes its folder explicitly. |
| `MAX_FILE_SIZE_MB` | Per file, 50 MiB by default. |
| `MAX_UPLOAD_SIZE_MB` | Per batch, 200 MiB by default. |
| `MAX_UPLOAD_FILES` | Up to 50 files per upload by default. Use positive integer limits. |
| `PDF_OCR` | Defaults to true. Set false, 0 or off to disable OCR on PDF pages with no selectable text. |

### Static access example

```dotenv
APP_ENV=production
RAG_API_KEY=<replace-with-a-unique-random-bearer-secret>
RAG_USERS='{"reader":{"tenant":"default","password_hash":"<hash>"}}'
```

Run `python -m rag_training.auth` interactively to generate a password hash. For tenants use `rag-training index ./alpha-docs --index-path .rag/tenants/alpha` and map users to `alpha`. Static keys can read the entire assigned index. These modes do not register the upload library.

---

## Environment reference / AI and quotas

| Variable | Use |
| --- | --- |
| `PRIVACY_MODE` | `private` by default. Choose `hybrid` for local embeddings and Groq text or `cloud` for Gemini embeddings and Groq text. |
| `ALLOW_EXTERNAL_AI` | Defaults to false. Set true explicitly for hybrid or cloud. |
| `ALLOW_CLOUD_FALLBACK` | Keep false. Automatic cloud fallback is rejected. |
| `LOCAL_EMBEDDING_MODEL` | `bge-small-en-v1.5` or `e5-small-v2`. Install the selected model, restart and reindex after a switch. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434`. Local inference accepts an HTTP loopback hostname and explicit port. |
| `OLLAMA_MODEL` | Local text model, default `qwen2.5:3b`. |
| `OLLAMA_VISION_MODEL` | Optional, blank by default. Use an installed local image model, including for hybrid and cloud visual requests. |
| `GROQ_API_KEY` / `GROQ_MODEL` | Supply a key for Groq. Default model `openai/gpt-oss-20b`. Use a compatible structured-output model. |
| `GEMINI_API_KEY` | Cloud embeddings use `gemini-embedding-2`. Code also accepts `GOOGLE_API_KEY` as a fallback key. This is unrelated to Google login. |

### Google users only

Guide 04 explains the required `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `DATABASE_URL`, `DOCGEMS_ORIGIN` and `DOCGEMS_INVITES`, plus optional `DOCGEMS_BOOTSTRAP_ID`. `PREMIUM_USER_IDS` is a comma-separated UUID list. Explicit portal plan and limit settings override defaults.

| Account limit | Free variable and default | Premium variable and default |
| --- | --- | --- |
| Storage, MiB | `FREE_STORAGE_MB` 250 | `PREMIUM_STORAGE_MB` 2048 |
| Files | `FREE_MAX_DOCUMENTS` 25 | `PREMIUM_MAX_DOCUMENTS` 250 |
| Daily | `FREE_DAILY_QUESTIONS` 50 | `PREMIUM_DAILY_QUESTIONS` 500 |
| Monthly | `FREE_MONTHLY_QUESTIONS` 1000 | `PREMIUM_MONTHLY_QUESTIONS` 10000 |

Quotas are shared across workspaces. Usage records UTC days. `DOCGEMS_TEST_DSN` is a separate integration-test setting described in guide 05.

---

## Optional services and productivity checks

| Capability | Local starting point | When to change it |
| --- | --- | --- |
| Document tools | Install the API extra, including ReportLab, python-docx and openpyxl | Rebuild an older container before testing exports. No Office license or new provider key is needed. |
| Processing | `DOCGEMS_JOB_QUEUE=false` | For hosted jobs apply 016 and configure document encryption before enabling workers. Development queues use SQLite. |
| Storage | `DOCGEMS_DOCUMENT_STORE=local` | Use OCI only after validating its dedicated bucket, permissions and migration. |
| Notifications | `DOCGEMS_EMAIL_PROVIDER=off` | Apply 017 for hosted inboxes. Configure a verified sender for Resend. Existing SMTP invitation settings remain separate. |

Run these checks from a disposable checkout with the test extra installed. Browser checks use synthetic data.

```powershell
python -m unittest discover -s tests -p "test_library.py" -v
python -m pip install playwright
python -m playwright install chromium
python -m scripts.check_productivity_ui
```

Read [deployment profiles](../COMMERCIAL_READINESS.md) before switching from the Windows launcher to a hosted server.

## Development and release workflow

### Command map

| Command or file | When to use it |
| --- | --- |
| `rag-training index <folder> --rebuild` | Recompute vectors instead of reusing saved document vectors. Review the source first. Avoid competing writers. |
| `rag-training migrate-index` | Import the legacy `.rag/index.json` into an empty Qdrant store. This is separate from SQL migrations. |
| `rag-training ask --help` | Inspect search, verification, context and trace options. CLI strategy defaults to standard. Pass `--strategy auto` to exercise web-style evidence checks. |
| `rag-training evaluate` / `dashboard` / `quality` | Run labeled evaluation, build a standalone HTML report and check thresholds. See guide 05 for reproducible inputs. |
| `scripts/setup_db_password.py` / `setup_database_url.py` | Interactive database provisioning. Follow guide 04 in order. |
| `scripts/check_auto.py` / `check_vision.py` | Run offline quality checks or a real local multimodal smoke test. |
| `python scripts/publish_releases.py` | Preview notes derived from merged tags and the changelog. Publication is a separate approved workflow. |

### Extending a feature

1. Start a feature branch. Place reusable logic in the relevant Python module. Keep the HTTP model, access dependency and registration consistent with neighboring routes. Validate ownership and workspace scope before accessing data.
2. Update the packaged HTML and associated request handling. The project uses setuptools package data and has no separate JavaScript compilation step. Keep dynamic text out of executable HTML.
3. Add fixtures for success, invalid inputs, unavailable dependencies and cross-user isolation. For schema changes add an ordered migration, grants, RLS checks and disposable database coverage.
4. Run tests and quality checks. Reinstall changed extras as needed. Build a wheel with `python -m pip wheel . --no-deps -w .rag/wheels`. Optional `context` installs tiktoken and `rerank` installs FlashRank. Install the `hnsw` extra before enabling `DOCGEMS_HNSW=1`. Review `LATENCY.md` before enabling experimental extractive answers.
5. Follow `RELEASING.md` for versions, documentation, explicit approval, tagged releases and GitHub checks. Keep secrets, private documents, runtime indexes and evaluation excerpts outside commits.
