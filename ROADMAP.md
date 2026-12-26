# RAG implementation roadmap

## Resume here

**Current.** Published [v1.20.6](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.20.6) via [PR #6](https://github.com/ravikumarm1882/RAG_Application/pull/6). Updated all [13 Markdown guides](output/06-visual-index.md), rendered 27 Mermaid diagrams and verified 98 local links. Post-merge [quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52008066463), [containers](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52008066447) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52008066521) passed. PDFs and runtime behavior are unchanged.

**Previous.** Published [v1.20.5](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.20.5) covering Phase 3, v1.20.0 through v1.20.5. Tagged commit `2b257a0` merged to main at `6539145` via [PR #5](https://github.com/ravikumarm1882/RAG_Application/pull/5). One combined v1.20.5 package covers extractive summaries, dated events and fields, automatic tags, duplicate review, numeric charts, PDF and Office exports, and cited reports. [User and deployment guide](DOCUMENT_PRODUCTIVITY.md). [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52006535644), [AMD64 and ARM64 containers](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52006535655) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52006535645) passed.

**Verified.** Python discovery ran 310 tests with 48 skips. All 76 Docker lab integration tests passed using mounted source, including isolated exports of same-name files. Desktop and mobile Chromium downloads, chart rendering, answer controls and workspace route checks passed. Release metadata and whitespace checks passed.

**Resume here.** Refresh the API extra for ReportLab on other installations. No new accounts, SQL changes or environment variables. Rules are English-oriented and approximate. Use browser print for multilingual PDFs. Hosted deployment and live cloud validation are pending. Preserve unrelated untracked files.

**Previous.** Published [v1.19.13](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.13) business email and notifications. Tagged commit `82a4166` merged to main at `8b8a8b5` via [PR #4](https://github.com/ravikumarm1882/RAG_Application/pull/4). [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52002793207), [AMD64 and ARM64 containers](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52002793222) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/52002793296) passed. Live delivery validation pending. [User and operator guide](NOTIFICATIONS.md). Covers Resend, invitations, welcome and security messages, document results, personal inbox, preferences and privacy export.

**Verified.** Python discovery ran 308 tests with 48 skips. All 76 Docker lab integration tests passed, including repeatable migration 017, tenant isolation and mocked Resend retries. Browser checks passed at 1280 and 390 pixels. Compose secret overlay, deployment shell syntax, release metadata and whitespace checks passed.

**Resume here.** Apply 017 after 016 in the intended hosted database. Resend is disabled by default. No live configuration or hosted database was changed and no external mail was sent. Verify the sending domain, configure a protected key, then test delivery with approved staging recipients before commercial rollout. Previous live cloud validation remains pending. Preserve unrelated untracked files.

**Previous.** Published [v1.19.12.5](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.12.5) covering all five subphases. Tagged commit `2343a0f` merged into main at `585405e` via [PR #3](https://github.com/ravikumarm1882/RAG_Application/pull/3). [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51996304211), [AMD64 and ARM64 containers](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51996304336) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51996304168) passed. Keep v1.20.0 on hold pending live staging validation. Preserve unrelated untracked handbook and output files. See [document operations](DOCUMENT_OPERATIONS.md).

1. v1.19.12.1 encrypted document storage, OCI integration and migration.
2. v1.19.12.2 persistent queues and indexing workers.
3. v1.19.12.3 retries, recovery and upload progress.
4. v1.19.12.4 recycling, expiry, lifecycle and reconciliation.
5. v1.19.12.5 isolation, performance, security and recovery validation in the disposable lab.

**Verified locally.** Python discovery ran 306 tests with 46 skips using TEMP and TMP on F because C fell below the 1 GiB readiness threshold. The Docker lab passed all five checks, including encrypted document and pending job recovery with separate PostgreSQL and Qdrant targets. A subsequent mounted-source run passed 73 tests, followed by all seven storage tests including background processing and expiry. Browser checks passed at 1280 and 390 pixels. Release metadata, deployment script syntax and whitespace checks passed. Synthetic SQLite claim and completion across 128 jobs and eight owners measured 9.90 ms median and 15.95 ms p95.

**Resume here.** Review storage capacity before more builds. No live settings, database or buckets changed. Apply migration 016 to isolated staging before enabling hosted jobs. Exercise real instance principal permissions, document migration, object integrity, tier changes and pruning with a dedicated staging prefix. Verify hosted worker restart under load, coordinated schedules, notification delivery and recovery before production. OCI replica tests used a fake client. Automatic mutation policies remain off by default.

**Previous.** Published [v1.19.12](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.12) at `0959da8` via [PR #2](https://github.com/ravikumarm1882/RAG_Application/pull/2). On main. Release branch `feature/v1.19.12-cloud-monitoring-backups`. [Operations](OPERATIONS.md) covers hosted super admin health, performance, alert thresholds and history, SMTP, coordinated encrypted archives, optional OCI upload, scheduling and isolated recovery. [Windows Docker lab](DOCKER_LAB.md) uses disposable loopback-only PostgreSQL and Qdrant. Keep docs/employee-handbook.pdf out of Git.

**Local verification.** All five Docker lab checks passed including 60 account tests and six operations tests. The lab restored PostgreSQL, files and a Qdrant snapshot and checked two workspace searches, member access, outsider denial and session exclusion. Desktop and mobile admin UI passed at 1280 and 390 pixels. 22 focused Windows checks passed after a Windows disk sampling fix. On main, [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51991697737), [container compatibility and recovery](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51991697794) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51991697856) passed. No migration required.

**Remaining.** Verify SMTP delivery, cron operation and restart behavior, remote Qdrant snapshot permissions, Object Storage upload and download, and hosted restore with matching key rings on isolated infrastructure. No live settings changed.

**Previous.** Published [v1.19.11](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.11) at `d8461eb` via [PR #1](https://github.com/ravikumarm1882/RAG_Application/pull/1).

**Verification.** 25 focused Python tests and 21 offline PowerShell checks passed. On main, [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51984878286), [AMD64 and ARM64 containers](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51984878345) and [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51984878389) passed.

**Live staging validation remains pending.** OCI CLI authentication, public subnet discovery and live preflight passed. Ingress and routes were reviewed. Hyderabad AD-1 rejected automated A1 attempts 1 through 3, latest observed at 18:42 UTC on 2026-12-26 due to capacity. Check the [retry log](tools/oracle-retry/README.md) and OCI console before starting another run. After allocation, follow the [staging runbook](ORACLE_STAGING.md) for public IP, SSH, DNS, mounted storage, HTTPS, Supabase sign-in, local inference, shared access and restart checks.

**Previous.** Published [v1.19.10.1](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.10.1) at `fcdb2fd` from `fix/v1.19.10.1-readiness`. Released on main before the Oracle staging phase.

**Verification.** Profile-aware readiness and legacy embedded vector migration passed 19 focused tests. Local development checks passed against Supabase and Qdrant Cloud. Staging and production correctly rejected localhost. Live hosted deployment remains unverified. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51967680521), [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51967680515) and [AMD64 and ARM64 container checks](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51967680508) passed.

**Previous.** Published [v1.19.10](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.10) at `300b829` from `feature/v1.19.10-qdrant-integration`. On main. Next is v1.19.11 Oracle Cloud deployment and staging validation. No implementation started. Keep the existing Qdrant and summarization branches. Exclude docs/employee-handbook.pdf.

**Verification.** [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51962117920), [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51962118052) and [container checks](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51962117988) passed. All 282 tests, both browser suites, packaging, PDF, release checks and temporary Qdrant v1.16.2 isolation, deletion and round-trip CLI migration checks passed locally. Test servers stopped. Embedded remains default. No user data migrated. Live Qdrant Cloud credentials, quotas and Vault remain unverified. See the [operator guide](QDRANT_CLOUD.md).

**Previous.** Published [v1.19.9.3](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.9.3) at 663672b covering the three [commercial readiness milestones](COMMERCIAL_READINESS.md).

**Verification.** 274 tests passed on disposable PostgreSQL (stopped), both browser suites, concurrent retrieval, snapshot reopen, index plans, packaging and PDFs passed. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51959251444), [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51959251504) and [AMD64 and ARM64 container builds and smoke tests](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51959251446) passed. Apply migration 015 after 014 before starting the upgraded service. Live Supabase migration, SMTP, OCI Vault, Oracle staging, full restore and stalled launcher recovery are unverified.

**Cloud infrastructure before Phase 3**

- **v1.19.10** Add opt-in Qdrant Cloud storage. Keep embedded Qdrant as the default. Document which data leaves the host, protect credentials, and test tenant isolation, migration, deletion and rollback with synthetic documents.
- **v1.19.11** Deploy a staging instance on Oracle Cloud. Verify persistent storage, HTTPS, Supabase sign-in, local inference, shared library permissions and restart recovery.
- **v1.19.12** Add cloud monitoring, alerts and coordinated backups. Rehearse an isolated restore and verify tenant access and retrieval after recovery.

**Phase 3 baseline.** Existing Quick summary and generated summary tools remain available.

**Released.** [v1.19.9](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.9) at `953eb75` cloud infrastructure readiness on `feature/v1.19.9-cloud-readiness` from main after the v1.19.8 release. Implemented [single-host deployment templates and preflight](CLOUD_READINESS.md) and shared library encryption migration. Disposable PostgreSQL suite passed (266 tests, server stopped). All four focused cloud tests passed after adding proxy coverage and strengthening the encryption test. Wheel, release metadata and PDF checks passed. Local preflight flags localhost as expected. Linux service, Caddy, live Supabase checks and restore drill remain unverified. No cloud resources provisioned. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51949713304) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51949713111) passed. Keep docs/employee-handbook.pdf out of Git.

**Released.** [v1.19.8](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.8) at `f19b8a2` from `feature/v1.19.8-tenant-isolation`. Implemented [shared libraries](ORGANIZATIONS.md), roles, invitations, private history and scoped quotas. All 262 tests passed on disposable PostgreSQL (stopped). Browser suites, wheel, PDF builds, release checks, [publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51948274379) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51948274387) passed. Live migration 014 and live multi-account checks remain pending. No self-service organization deletion.

**Previous.** [v1.19.7](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.7) published at `c935750` from `feature/v1.19.7-performance-stability` from 7777cbf. Implemented [pooling, indexed history, metadata caching, pagination, launcher monitoring and benchmarks](PERFORMANCE.md). All 261 tests passed on disposable PostgreSQL (stopped). Both browser fixtures, package build, release metadata and PDF builds passed. Updated optional 013 for transaction-wrapped SQL editors. Full-script transaction and rerun test passed with two valid indexes on disposable PostgreSQL. User reports running migration 013 in Supabase. Live index validity has not been independently verified. Live Supabase latency and actual stalled launcher recovery remain unverified. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51946236651) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51946236666) passed. Keep docs/employee-handbook.pdf out of Git.

**Previous.** [v1.19.6](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.6) published at `5518010` from `feature/saas-redesign` from 8f6bdcf. Implemented routed layouts, upload and chat handoff, saved context, account pages and navigation. [Report, routes and screenshots](SAAS_REDESIGN.md). Home sign-in now opens a dialog, and dashboard startup uses four API calls in the Private AI browser fixture. All 255 tests passed with disposable PostgreSQL (stopped), both browser fixtures passed, and the wheel built. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51939482224) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51939482182) passed. Live OAuth, production latency and physical devices remain unverified. Stay on main until requested. The next feature milestone remains v1.20.0. Keep docs/employee-handbook.pdf out of Git.

**Previous.** [v1.19.5](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.5) published at `d1b334a` from `feature/v1.19.5-inference-controls`. Implemented [inference controls](INFERENCE.md), API retry hints and CI load simulation. PostgreSQL run passed except a cancellation mock fixed and retested in all nine routing tests. API, inference, browser (390 and 1280), automatic quality, metadata and PDF builds passed. Disposable PostgreSQL stopped. Hardware throughput and live signed-in use unverified. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51932372922) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51932372866) passed including full hosted tests and browser checks. Stay on main until requested. Next phase is v1.20.0, advanced document summarization. Keep docs/employee-handbook.pdf out of Git.

**Previous.** [v1.19.4](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.4) published at `5611065` from `feature/v1.19.4-answer-verification`. Implemented claim verification, request-local explanations, mixed-answer notices and a labeled CI benchmark. All 22 fixture decisions and existing offline quality checks passed. All 245 tests passed with disposable PostgreSQL (stopped). Desktop and mobile fixtures passed at 1280 and 390 pixels. Local qwen2.5:3b answered from a single policy and withheld an answer for two opposing policies. Release metadata passed and five PDF guides opened. See [verification guide](ANSWER_VERIFICATION.md). Live signed-in use and broader multilingual accuracy remain unverified. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51924686195) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51924686067) passed. Stay on main until requested. Next phase is v1.19.5. Keep docs/employee-handbook.pdf out of Git.

### Previous release

**Current - 26 December 2026.** [v1.19.3](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.3) published at `19a67d1` from `feature/v1.19.3-multi-document-reasoning` from main `420f553`. [Comparison guide](MULTI_DOCUMENT.md). Chat uploads persist in the active workspace. Two to six selected documents support per-file retrieval and independent cited line selection. Local table and conflict checks, read-only version review, CSV export and print are implemented. No migration, reindex or new environment setting required.

**Verification.** Mobile and desktop fixtures passed at 390 and 1280 pixels. Synthetic benchmark covered 6/6 documents, verified 24/24 references and detected 6/6 labeled conflicts without extra flags. Local qwen2.5:3b selected both sources for approval rules and different leave allowances. An initial free-form comparison omitted a file and was replaced by one required line selection per document. All five PDFs built and opened. Live signed-in use, real-world conflict accuracy and browser PDF output are unverified.

**Next action.** All 236 tests passed with disposable PostgreSQL (now stopped). Automatic answer-quality and release metadata checks passed. Keep docs/employee-handbook.pdf out of Git. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51921987708) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51921987712) passed. Stay on main until requested. Next planned phase is v1.19.4.

### Previous release

**Previous.** [v1.19.2](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.2) published at `d0eceb2` from `feature/v1.19.2-advanced-retrieval` from main `8ed29f7`. [Selective hybrid ranking](ADVANCED_RETRIEVAL.md), paired recall benchmarks, CI checks and user guidance are included. No migration, new environment settings or reindex required.

**Verification.** 225 tests passed with disposable PostgreSQL (stopped). Eight focused tests passed after tightening identifier boundaries. Browser fixtures passed at 390 and 1280 pixels. Automatic quality and release checks passed, and all five PDF guides were rebuilt and opened. The paired comparison retained full line recall on existing fixtures and found all eight synthetic exact matches. HNSW recall@10 was 0.963. Policy p95 rose from 2.07 to 2.46 ms on the warmed sample. Live signed-in use and larger production corpora remain unverified.

**Next action.** [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51918925638) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51918925595) passed. Stay on main until requested. Keep docs/employee-handbook.pdf out of Git. The next planned phase is v1.19.3.

### Previous release

**Current - 26 December 2026.** [v1.19.1.1](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.1.1) published at `fbe8fc8` from `fix/v1.19.1.1-policy-retrieval` from main `2ec5d9d`. Conversational query cleanup, separate empty search and unverified answer messages, scoped excerpts for unverified answers and low model capacity, and test policy isolation. No migration or reindex required.

**Verification.** 217 tests passed with disposable PostgreSQL (stopped). Browser fixtures passed at 390 and 1280 pixels. Both copied indexes passed the policy query in keyword and hybrid modes. A synthetic policy yielded a verified answer with explicit qwen2.5:3b. Automatic routing found insufficient memory. After adding a capacity fallback, all 217 tests passed again and the synthetic test returned a matching excerpt. Live signed-in chat remains unverified. No user configuration changed.

**Next action.** [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51916429155) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51916429128) passed. Stay on main until the next branch is requested. The next planned phase is v1.19.2. Keep docs/employee-handbook.pdf out of Git.

### Previous release

**Current - 26 December 2026.** [v1.19.1](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.1) published from commit `d07d054` on `feature/v1.19.1-resource-aware-local-routing` from main `7af0613`. [Intelligent local routing](MODEL_ROUTING.md) includes opt-in task and hardware rules, approved digest checks, a single backup, one-question selection, admin settings, help and updated guides. Fixed defaults remain active until configured.

**Verification.** 213 tests passed with disposable PostgreSQL, now stopped. Browser checks passed at 390 and 1280 pixels. A temporary local Ollama policy selected qwen2.5:3b and returned the expected JSON. All five PDFs rebuilt and opened. Release metadata passed. GPU decisions use simulated tests. Live GPU behavior, production deployment and comparative quality and latency remain unverified.

**Deployment.** On 26 December 2026 the user confirmed [migration 012](migrations/012_session_audit.sql) was applied to Supabase. Live sign-in, sign-out and audit history still need verification. IP recording defaults to off and audit retention to indefinite.

**Next action.** [Publishing](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51910264281) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51910264282) passed. Maintenance work continues in the checkpoint above. Keep docs/employee-handbook.pdf out of Git. No migration or environment changes for routing. The next planned phase is v1.19.2.

### Earlier checkpoints

**Current · 26 December 2026.** [v1.19.0.1](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.0.1) tagged at `81a3589` was developed on `feature/v1.19.0.1-account-navigation-session-management` at base `3881825`. See [account navigation](SESSION_MANAGEMENT.md) and [sign-in auditing](SIGN_IN_AUDIT.md). Changes include session controls, alerts, history, exports, restricted identity lookup and four-part release support.

**Verification.** All 204 tests passed on the final run using disposable PostgreSQL (now stopped). Additional masked IPv6, changed-device alert and logout checks passed. Browser fixtures passed at 390 and 1280 pixels. All five PDF guides rebuilt and opened. Release metadata passed. Live Google authentication, physical devices and deployment are unverified.

**Checkpoint · 25 December 2026.** [v1.19.0](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.19.0) published at `77f80ef`. [Publication](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51818586850) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51818586883) passed.

**Published · v1.18.3 [Appearance and accessibility](ACCESSIBILITY.md).** Branch `feature/v1.18.3-appearance-accessibility`, base `92232a3`. Workspace and admin appearance, account and browser persistence, reader compatibility, keyboard and mobile controls, temporary chat, inline help, documentation and five PDF guides are included.

**Verified 25 December.** 192 tests passed with disposable PostgreSQL on port 56318, now stopped. Chromium fixtures passed at 390 and 1280 pixels for account, admin and local settings, keyboard controls, preview and temporary chat. Release metadata, PDF build and page counts passed. Live Supabase, physical devices and screen readers remain unverified. No additional migration or environment changes for v1.18.3.

**Published.** v1.19.0 on `feature/v1.19.0-local-model-management` from `cd7d5db`. Implemented [local models](LOCAL_MODELS.md), approval enforcement, admin controls, help and tests. Browser checks passed at 390 and 1280 pixels. Temporary loopback Qwen and ONNX checks passed. All 198 tests passed with disposable PostgreSQL, now stopped. Five PDF guides rebuilt and opened. Release metadata and diff checks passed. Health checks are on demand. Live Supabase and production restart/reindex remain unverified. No new migration or environment keys. Public release notes verified.

**Merged to main.** v1.18.4 developed on `feature/v1.18.4-workspace-preference-inheritance` from `fa005e9`. Implemented [workspace overrides](WORKSPACE_PREFERENCES.md), controls, help and documentation. Chromium passed at 390 and 1280 pixels. Switching workspaces passed at both widths. After fixing the appearance response, all 193 tests passed with disposable PostgreSQL (now stopped). Five PDFs rebuilt and opened. Release metadata passed. Live Supabase remains unverified. Migration 011 is sufficient. Upgrade workers together. Branch creation for v1.19.0 authorized. Preserve the unrelated untracked employee handbook. Publication requires separate instructions.

**Verification.** Published v1.18.2 at `5d6aaf8`. [Release](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51617862520) and [RAG quality](https://github.com/ravikumarm1882/RAG_Application/actions/runs/51617862653) workflows passed, including desktop and mobile browser checks. Public notes matched the changelog. 191 tests passed with disposable PostgreSQL. Simulated browser tests passed at 390 and 1280 pixels. The five-case Deep Research check recovered all expected citation starts and correctly declined both unsupported questions. Local Hindi and Telugu requests returned English despite verified quotes. See [benchmark details](LATENCY.md) and [the feature guide](ANSWER_CUSTOMIZATION.md).

### v1.18.2 implementation checklist

- [x] Validate each requested attribute against the right document and subject. Test complete, missing and conflicting evidence, incorrect prices and unnecessary refusals. Preserve exact quotes and file scope.
- [x] Render safe Markdown, numbered steps, lists and tables with inline citations and expandable evidence. Add copy answer and copy table controls.
- [x] Extend existing length, tone, format and language settings. Add audience level, reusable instruction templates and sections such as summary, findings and recommendations.
- [x] Add Regenerate, Simplify and More detail without requiring users to retype questions. Preserve document selection, temporary chat behavior and usage accounting.
- [x] Evaluate multilingual answers, starting with English, Hindi and Telugu. Check citation fidelity, latency and answer quality before expanding language options.
- [x] Refresh user help, documentation, PDFs and local tests.

### Planned phases

Private AI comes first. Keep inference local and external fallback disabled for private deployments. Future versions are proposals. Reassess scope based on quality, operating costs and user feedback.

| Phase | Version | Deliverable |
|---|---|---|
| 1 · Personalization | v1.18.0 | Released · User preferences, account storage, API and settings UI |
| | v1.18.1 | Released · Quick, Balanced and Deep Research |
| | v1.18.2 | Released · Advanced customization and evidence quality, as detailed above |
| ✓ | v1.18.3 | Published · Appearance and accessibility, including keyboard navigation and temporary chat refinements |
| | v1.18.4 | Implemented · Workspace preference inheritance and explicit overrides |
| 2 · Private AI intelligence | v1.19.0 | Published - Local model management, approved models and health monitoring |
| | v1.19.0.1 | Implemented - Account navigation and session management |
| | v1.19.1 | Implemented - Intelligent local model routing by task and available resources |
| | v1.19.2 | Implemented - Advanced retrieval, selective reranking and recall benchmarks |
| | v1.19.3 | Implemented - Multi-document reasoning, comparisons and contradiction detection |
| | v1.19.4 | Implemented - Answer quality, evidence verification and abstention calibration |
| | v1.19.5 | Implemented - Inference performance, concurrency and resource controls |
| | v1.19.6 | Implemented - Workspace redesign, sign-in dialog and page loading |
| | v1.19.7 | Implemented - Performance and stability |
| | v1.19.8 | Implemented - Organization management and tenant isolation |
| | v1.19.9 | Implemented - Cloud infrastructure readiness |
| | v1.19.9.1 | Released in v1.19.9.3 - Performance, pagination, diagnostics and recovery |
| | v1.19.9.2 | Released in v1.19.9.3 - Organization lifecycle, tenant isolation, roles, quotas and audit |
| | v1.19.9.3 | Released in v1.19.9.3 - Containers, deployment profiles, ARM64 and configuration |
| | v1.19.10 | Released - Qdrant Cloud integration |
| | v1.19.10.1 | Released - Profile-aware readiness and legacy migration |
| | v1.19.11 | Released - Oracle Cloud deployment tooling and automated provisioning (live staging pending) |
| | v1.19.12 | Released - Cloud monitoring, backup and recovery |
| 3 · Document productivity | v1.20.0 | Advanced document summarization |
| | v1.20.1 | Structured information and timeline extraction |
| | v1.20.2 | Classification, automatic tagging and duplicate detection |
| | v1.20.3 | Advanced table and chart analysis |
| | v1.20.4 | PDF, Word and Excel exports |
| | v1.20.5 | Citation-backed report generation |
| 4 · Commercial readiness | v1.21.0 | Subscription plans and feature entitlements |
| | v1.21.1 | Resource usage and cost monitoring |
| | v1.21.2 | Payments and billing |
| | v1.21.3 | Organizations, teams and shared workspaces |
| | v1.21.4 | Enterprise administration and policy enforcement |
| | v1.21.5 | Production hardening and deployment automation |
| 5 · Optional external AI | v2.0.0 | Assisted AI with local embeddings, external generation and explicit consent |
| | v2.1.0 | Cloud AI with separate consent for external document processing |
| | v2.2.0 | AI credits, provider cost tracking and spending limits |
| | v2.3.0 | Optional bring your own key for advanced and enterprise users |
| | v2.4.0 | Policy-aware multi-provider routing |

### Every phase

1. Track the current branch, completed changes, open issues and next action here. Keep server credentials separate from user preferences. Plan for platform-managed keys by default when external AI is introduced.
2. Test regressions, account isolation and privacy. Use disposable PostgreSQL for database tests. Check mobile and desktop flows and benchmark affected retrieval or generation paths.
3. Add help beside new settings and update the in-app user guide. Create feature guides as needed. Refresh affected Markdown and PDF guides, README, changelog, package version, evaluation notes, workflows and this roadmap.
4. For an approved release, follow [RELEASING.md](RELEASING.md). Commit, push, merge to main, tag and publish as authorized. Verify both GitHub workflows, the public release and notes. Record the verified tag, commit, deployment status and next milestone.

## Earlier implementation history

Review each phase after its tests pass. Keep the default CLI behavior stable while comparing new strategies.

1. **Retrieval evaluation (reviewed).** Use the labeled policy questions, evidence line recall, MRR, negative empty rate and P95. Verify ranking with multiple passages in tests.
2. **Hybrid retrieval (v0.3.0).** Fuse dense and BM25 ranks using stable passage identifiers. Compare modes on a multi-passage fixture and test provider outages.
3. **Document structure (v0.3.0).** Split Markdown by section, preserve line references and parent metadata, then rerun the benchmark.
4. **Reranking (v0.4.0).** Compare a local cross-encoder and diversity selection against fusion for quality and latency.
5. **Evidence checks (v0.5.0).** Budget context, verify claim support and test unsupported numbers and contradictory evidence.
6. **Index efficiency (v0.6.0).** Cache embeddings by model and content hash. Test incremental edits, deletions and atomic replacement.
7. **Reliability (v0.7.0).** Add privacy-aware tracing, bounded retries, deadlines and circuit breakers. Test simulated failures.
8. **Corrective retrieval (v0.8.0).** Decompose complex queries and retry weak evidence within a fixed budget. Evaluate abstention.
9. **Service layer (v0.9.0).** Add an API, concurrency controls and access checks. Test isolation and load.
10. **Graph and agent experiments (v1.0.0, reviewed in Phase 15).** Use automatic traversal for a single unambiguous path. Keep the planner opt-in. See the [review and evidence](EVALUATION.md#graph-and-agent-review).

## DocGems application

[Release history](CHANGELOG.md) covers the product features delivered through v1.17.0.

| Release | Delivered capability |
| --- | --- |
| v1.0.0 | Linked-document retrieval with graph and agent options |
| v1.1.0 | Evaluation reports for ranking, grounding, robustness and cost |
| v1.2.0 | Evaluation dashboard, historical comparisons and CI regression checks |
| v1.3.0 | Authenticated document search in the browser |
| v1.4.0 | Browser sessions over HTTPS and loopback development access |
| v1.5.0 / v1.5.1 | Chat, uploads, background indexing, DocGems branding and PDF page citations |
| v1.6.0 | Private local embeddings and Ollama generation by default |
| v1.7.0 | Google sign-in, invitations and account roles |
| v1.8.0 | Per-account document libraries and indexes |
| v1.9.0 | Private chat history |
| v1.10.0 | Per-user quotas and usage reporting |
| v1.11.0 | Admin portal and account controls |
| v1.12.0 | Session management, retention, encrypted export and account deletion |
| v1.13.0 | Organization, previews, OCR, version restoration and file-scoped chat |

14. **Advanced chat (v1.14.0).** Branch, edit and regenerate saved messages, search and organize chats, suggest follow-ups, stop requests, export transcripts and collect feedback. See the [upgrade guide](ACCOUNTS.md#advanced-chat-in-v1140).
15. **RAG intelligence and accuracy (v1.15.0).** Added automatic link traversal, evidence checks, confidence labels, precise citation locations and new labeled evaluations. See the [graph and agent review](EVALUATION.md#graph-and-agent-review).
16. **Knowledge bases and workspaces (v1.16.0).** Isolate documents, chats, instructions and indexes by workspace. Choose or create a destination during upload, search across collections and transfer knowledge bases with portable ZIPs. See the [workspace guide](ACCOUNTS.md#knowledge-bases-and-workspaces).
17. **Document intelligence (v1.17.0).** Added document summaries, comparison, table and fact extraction, multilingual learning tools, Office formats, image OCR and optional local vision. See [the tool guide](README.md#document-intelligence).
18. **External data connectors (planned).** Connect document sources and synchronize selected content into workspaces.

## Privacy and account lifecycle releases

Each version has its own branch and review. Only the current branch is created before its review. Phase 18 remains separate.

| Version | Branch | Scope | Status |
| --- | --- | --- | --- |
| 1.17.1 | `feature/v1.17.1-privacy-retention` | Retention defaults, preview, reminders and startup cleanup | Released |
| 1.17.2 | `feature/v1.17.2-account-deletion` | Account deletion, Supabase Auth cleanup, retries and re-registration policy | Released |
| 1.17.3 | `feature/v1.17.3-document-encryption` | Document encryption, migration and key management | Released |
| 1.17.4 | `feature/v1.17.4-chat-encryption` | Chat and sensitive database field encryption | Released |
| 1.17.5 | `feature/v1.17.5-privacy-administration` | Privacy administration, audit pseudonymization and cleanup monitoring | Released |

Production readiness also covers encrypted infrastructure, managed keys and the backup lifecycle. Review the hosting environment separately.

## Personalized Private AI

**v1.18.1 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.18.1)** on `feature/v1.18.1-answer-modes`. [Quick, Balanced and Deep Research](ANSWER_MODES.md) add per-request depth, selective ranking, evidence budgets and a chat override. Model routing and user-selectable external AI remain future work.

**v1.18.0 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.18.0)** on `feature/v1.18.0-user-preferences`. Account preferences, request-specific writing and search settings, temporary replies, reader appearance, inline help and the [user guide](USER_PREFERENCES.md).

## Retrieval performance

**v1.17.6 · [Released](https://github.com/ravikumarm1882/RAG_Application/releases/tag/v1.17.6)** on `feat/retrieval-latency`. Cached hybrid search, MiniLM score reuse, optional HNSW and local inference timings are implemented. [Benchmark results](LATENCY.md) include the remaining comparison error. Validate recall on larger representative collections before enabling approximate search by default.

Follow the [release and approval process](RELEASING.md) for every phase.
