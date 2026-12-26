# Releasing DocGems

**v1.20.0–5** Run [productivity verification](DOCUMENT_PRODUCTIVITY.md), including the hosted workspace export test and desktop/mobile downloads. Refresh the API extra for PDF generation. No new service or migration is needed.

**v1.19.13** Run migration 017, notification isolation, mocked delivery and desktop/mobile inbox tests in the lab. Record live delivery status separately. See [notification rollout](NOTIFICATIONS.md).

**v1.19.12.1–5** Verify migration 016 in the disposable lab, run the storage suite and encrypted restore, and record the [staging checklist](DOCUMENT_OPERATIONS.md). Keep live validation status explicit.

**v1.19.12** Run the [Docker lab](DOCKER_LAB.md), browser and operations tests. Check that an isolated restore preserves access boundaries and retrieval. Record unverified delivery or deployment steps. Check [backup prerequisites](OPERATIONS.md) before enabling scheduled work.

**v1.19.10** [Qdrant Cloud is optional](QDRANT_CLOUD.md). Embedded storage remains the default. Verify isolation, migration, deletion and rollback with synthetic data before rollout.

**v1.19.9.1 through v1.19.9.3** See [commercial deployment and upgrade instructions](COMMERCIAL_READINESS.md). Apply migration 015 after 014 before using updated organization features.

For v1.19.9 verify [cloud preflight](CLOUD_READINESS.md), organization encryption migration and disposable PostgreSQL role checks. No additional SQL migration is needed.

v1.19.8 adds [Organizations](ORGANIZATIONS.md) for Supabase accounts. Apply migration 014 after 012, restart and verify shared access, invitation expiry and member removal before rollout.

For v1.19.7 install the updated API extra and follow the [performance checks](PERFORMANCE.md). Test connection reuse and rollback, both browser suites, launcher ownership, paged history and document cache invalidation. Run optional migration 013 as a single script during a quiet period.

For v1.19.6 run the PostgreSQL suite, `python -m scripts.check_answer_ui` and `python -m scripts.check_workspace`. Check [sign-in, saved context, route access and dashboard requests](SAAS_REDESIGN.md). Restart the application after updating. No migration or reindex is required.

For v1.19.5 run the PostgreSQL suite and browser checks. Review [local inference limits](INFERENCE.md) and verify busy responses, cancellation and recovery before tuning capacity.

For v1.19.4 run `python -m scripts.check_verification`, `python scripts/check_auto.py`, the PostgreSQL suite and browser checks. Review [false answers and false abstentions](ANSWER_VERIFICATION.md). No migration or reindex is required.

For v1.19.3 run `python -m scripts.compare_documents`, browser checks and PostgreSQL tests. Review [comparison limitations](MULTI_DOCUMENT.md), file replacement confirmation, quota enforcement, version isolation, CSV export and mobile controls. No migration or new environment setting is needed.

For v1.19.2 run `python -m scripts.recall --check` after caching evaluation models. Review the [paired benchmark](ADVANCED_RETRIEVAL.md), HNSW check and `python scripts/check_auto.py`. No migration, reindex or settings change is required.

For v1.19.1.1 test "Ge me Policy details from the document" against a policy fixture. Check keyword and hybrid retrieval, a named group absent from the policy, empty results and unverified excerpts in chat. No migration, reindex or settings changes are needed.

For v1.19.1 follow the [routing checklist](MODEL_ROUTING.md). Test existing policies with routing off, approved task preferences, changed digests, one-question selection and a failed generation. Run browser checks and the PostgreSQL suite. No additional migration or environment change is needed.

For v1.19.0.1 apply migration 012 to the disposable database after 011 and review [audit checks](SIGN_IN_AUDIT.md). Verify retention on disposable records, denied access, alert thresholds and CSV and Excel downloads. Then run unittest discovery with disposable PostgreSQL and `python -m scripts.check_answer_ui`. Check [sign-out](SESSION_MANAGEMENT.md) across roles, devices and tabs, including session expiry and isolation between usernames on the same tenant.

For v1.19.0 run unittest discovery with disposable PostgreSQL and `python -m scripts.check_answer_ui`. Verify [local model management](LOCAL_MODELS.md) with a temporary policy, including offline handling, digest replacement, role restrictions and embedding restart. Keep production model settings unchanged.

For v1.18.4 run `python -m scripts.check_answer_ui` and unittest discovery with disposable PostgreSQL. Check workspace isolation, explicit Automatic, stale writes, inherited changes and single-question precedence. Review [upgrade compatibility](WORKSPACE_PREFERENCES.md) before deployment.

For v1.18.3 run `python -m scripts.check_answer_ui` and the PostgreSQL account tests. Verify [appearance](ACCESSIBILITY.md) at both viewport sizes, keyboard focus, admin navigation and saved versus temporary chat before publishing.

For v1.18.2 run `python -m scripts.check_answer_ui` with Playwright and Chromium installed. It intercepts browser requests with fixtures. Also run the PostgreSQL tests and review language smoke results and comparison regressions in [the latency report](LATENCY.md).

For v1.18.1, check the [mode guide](ANSWER_MODES.md), saved defaults, one-question overrides, file filters and abstentions. Review the [benchmark](LATENCY.md) with the installed model before making latency or quality claims.

For new user-facing settings, update inline help, the in-app guide, [user documentation](USER_PREFERENCES.md) and relevant technical guides. Check the profile panel on mobile and desktop. For v1.18.0, verify migration 011, account isolation, encrypted preference rotation, export and deletion on a disposable PostgreSQL instance before release.

Before tagging, run `python scripts/check_release.py` with Python 3.11 or newer. Both workflows check that the package version matches the first changelog entry. Only the publishing job has write access. A version bump alone does not publish a release.

For retrieval changes, review [the latency report](LATENCY.md), run `python -m scripts.vector_latency --min-recall 0.90` with the HNSW extra installed, and check the RAG quality artifact. Review quality before pushing a release tag. Publishing and quality run independently on main.

For each phase or privacy patch version, complete implementation, update README, the roadmap, release notes and affected guides, then review the diff, migrations and test results. Report the scope and limitations to the project owner. Obtain explicit approval covering the commit, push, merge, release and next branch before publishing. Approval applies to one phase only.

For the [privacy sequence](ROADMAP.md#privacy-and-account-lifecycle-releases), prepare the changelog, account guide, README, roadmap, affected output guides and PDFs, and workflow changes before review. Use `python scripts/build_docs_pdf.py` to regenerate guides. Stop for approval before committing, pushing or merging. After approval mark the reviewed version released, verify both workflows and published notes, then create only the next scheduled branch from updated main.

1. On the feature branch, update the application version and add a section at the top of CHANGELOG.md. Copy the previous heading format, including the em dash. Describe user-visible changes, setup steps and limitations. Review commit subjects for sensitive information.
2. Run the tests and commit the reviewed files. Create an annotated vMAJOR.MINOR.PATCH tag (or vMAJOR.MINOR.PATCH.REVISION for a maintenance release) on the release commit. Push the feature branch and the specific tag to origin. Run `python scripts/publish_releases.py` to preview the notes.
3. Confirm the phase approval covers merging to main. Preserve the tagged commit with a fast-forward or merge commit. Squashing or rebasing can leave the tag outside main.
4. Push main. The Publish DocGems releases workflow checks stable version tags reachable from main, oldest first. It uses the changelog when available and generates notes from non-merge commit subjects otherwise. Existing releases and drafts are skipped. Only the highest merged version is marked latest when created.
5. Check the Actions run and the published release. If a tag arrived late or publishing failed, run Publish DocGems releases manually from main. Correct already published notes separately on GitHub.
6. Create and push the next feature branch from updated main. Ask for approval before starting implementation.

Publishing requires GitHub Actions with contents write permission. The workflow uses the temporary repository token. No local application secrets are needed.
