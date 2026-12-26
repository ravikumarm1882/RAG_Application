# RAG evaluation

[Verification benchmark](ANSWER_VERIFICATION.md) compares unsupported answers with false abstentions on 22 fixed cases. Run `python -m scripts.check_verification`. The CI report contains case numbers and counts only, plus elapsed time.

Run `python -m scripts.compare_documents` for [selected-file coverage, conflict flags and source fidelity](MULTI_DOCUMENT.md). The synthetic cases use deterministic vectors and exclude generation. CI includes the JSON report in the RAG quality artifact.

Run `python -m scripts.recall --check` to compare warmed hybrid retrieval on the same indexes with and without selective ranking. The [benchmark guide](ADVANCED_RETRIEVAL.md) covers fixtures, metrics, timing and CI limits.

For [automatic model routing](MODEL_ROUTING.md), compare fixed and automatic policies with identical questions and evidence. Separate cold loads from warm runs. Report retrieval, ranking, first token and total latency alongside answer quality, fallback counts and abstentions per task.

For v1.19.0.1 apply migration 012 to the disposable database after 011 and review [audit checks](SIGN_IN_AUDIT.md). Verify retention on disposable records, denied access, alert thresholds and CSV and Excel downloads. Then run unittest discovery with disposable PostgreSQL and `python -m scripts.check_answer_ui`. Check [sign-out](SESSION_MANAGEMENT.md) across roles, devices and tabs, including session expiry and isolation between usernames on the same tenant.

For v1.19.0 run unittest discovery with disposable PostgreSQL and `python -m scripts.check_answer_ui`. Verify [local model management](LOCAL_MODELS.md) with a temporary policy, including offline handling, digest replacement, role restrictions and embedding restart. Keep production model settings unchanged.

For v1.18.4 run `python -m scripts.check_answer_ui` and unittest discovery with disposable PostgreSQL. Check workspace isolation, explicit Automatic, stale writes, inherited changes and single-question precedence. Review [upgrade compatibility](WORKSPACE_PREFERENCES.md) before deployment.

For v1.18.3 run `python -m scripts.check_answer_ui` and the PostgreSQL account tests. Verify [appearance](ACCESSIBILITY.md) at both viewport sizes, keyboard focus, admin navigation and saved versus temporary chat before publishing.

For v1.18.2 run `python -m unittest tests.test_customization` for deterministic evidence checks and `python -m scripts.check_customization` with Ollama for a local English, Hindi and Telugu smoke test. Script detection alone cannot establish fluency or translation quality. See [results](LATENCY.md).

Use `python -m scripts.latency --answer-mode balanced --answers 3` to benchmark a private chat profile on the isolated golden fixture. Substitute `quick` or `deep`. Use `--answer-start 9 --answers 5` for comparisons, incident reporting and unsupported questions. The generation range is zero-based. Retrieval metrics always cover the full set. Profile runs use the automatic graph strategy, workspace depth six and each mode's own context and ranking policy. See [latency measurements](LATENCY.md).

The CLI benchmarks use pipeline defaults and do not load signed-in account preferences. For personalized Private AI, test explicit search modes and compare the same questions with default and custom writing guidance. Check that source quotes remain verbatim and inspect language quality separately. Run the account integration tests with an isolated PostgreSQL database to verify temporary replies and account isolation.

For [local latency benchmarks](LATENCY.md), compare first and repeated queries separately. CI stores synthetic exact and HNSW timings in `vector-latency.txt` in the `rag-quality` artifact. It requires recall@10 of at least 0.90 on the synthetic fixture. Timing is informational because runner speed varies. Test Ollama TTFT, citation coverage and answer relevance locally with the same model and context settings.

The CLI saves one JSON array and one aggregate CSV per invocation. It updates both files after each completed mode. JSON contains per-question rankings, evidence misses, scores, usage, timings, references, generated claims and citations when applicable. CSV has one row per configuration. The run folder includes UTC time and a unique suffix. Git ignores the default location.

## Dashboard and history

`rag-training dashboard` scans `.rag/evaluations` for `results.json` recursively. Supply `--results-dir` to limit the scan to a directory or one results file and `--output` to change the HTML destination. The HTML is a static snapshot. It contains questions and quoted text, uses no external scripts, and works without a server. Keep real customer reports private.

Consolidated copies are counted once. Runs match on dataset content hash, retrieval and ranking settings, K, strategy, model identities, offline and answer settings, and passage count. The index generation and package version can change. Keep unrelated corpora in separate results directories because equal passage counts alone cannot establish source equivalence. Timestamps are UTC. Click a history bar to inspect that run. The metrics table shows raw differences from the previous matching run.

Question review flags execution errors, evidence misses, incorrect answers to unsupported questions, false abstentions, failed reference entailment, unsupported claims, citation mismatches and canary leaks. A question can have multiple flags. Review the cited text before drawing conclusions about automated judgments.

## Thresholds and automation

`rag-training quality` checks the latest run for each configuration. It writes JSON including actual values, thresholds, comparison values and outcomes. A failed check returns exit code 1. Customize [the default targets](rag_training/thresholds.json) by copying the file and supplying `--thresholds path/to/rules.json` to either command. A minimum or maximum is inclusive. A max_drop of 0.03 permits a decline of three percentage points on a 0–1 metric. max_increase works in the opposite direction. Answer rules apply only to runs with answer evaluation. Missing required values and index changes fail. Relative checks show no baseline on a first run.

Without an explicit baseline, relative checks use the immediately preceding matching configuration. With `--baseline`, both current and baseline inputs must contain the same configurations. Missing or additional configurations fail. A baseline can be a results file, a directory of previous results or an array of aggregate rows with matching configuration fields. Use a separate output path to avoid overwriting previous checks.

The [GitHub Actions workflow](.github/workflows/rag-quality.yml) runs on pull requests, pushes to main and manual dispatch. It installs test dependencies, runs the suite, downloads or restores pinned public ONNX weights and evaluates only the bundled sample data. It needs no Gemini or Groq credentials. The workflow retains its reports and HTML in the rag-quality artifact for 14 days, including on failed checks when files are available.

The dashboard shows aspirational targets. CI enforces [regression limits](quality/ci.json) against [frozen v1.1.0 aggregate measurements](quality/baseline.json). The reference runs answered one of two unsupported questions on each policy and robustness set. The linked-document extractor had zero reference entailment. These historical results describe the frozen comparison. The application uses automatic retrieval, evaluated separately in the [current checks](#automatic-retrieval-follow-up). Passing CI does not imply meeting every target. Review changes to the baseline separately when datasets or model versions change.

To reproduce CI, download the offline weights as described in the README and use a fresh results directory.

```powershell
rag-training evaluate --offline-docs docs --answers --mode hybrid --k 2 --results-dir .rag/ci
rag-training evaluate --offline-docs docs --answers --mode hybrid --k 2 --dataset datasets/robustness.jsonl --results-dir .rag/ci
rag-training evaluate --offline-docs datasets/linked/docs --answers --mode hybrid --strategy graph --k 3 --dataset datasets/linked/questions.jsonl --results-dir .rag/ci
rag-training dashboard --results-dir .rag/ci --output .rag/ci/dashboard.html
rag-training quality --results-dir .rag/ci --baseline quality/baseline.json --thresholds quality/ci.json --output .rag/ci/quality.json
```

## Reading scores

Scores are macro averages across applicable questions. See `sample_counts` in JSON for each denominator. Undefined scores are absent or null. Failed requests count toward `error_rate` and never count as correct abstentions. CLI evaluation returns a nonzero exit code if requests fail or the index changes. Review failures before comparing quality averages.

| Metric | Definition |
|---|---|
| Line recall@K | Fraction of distinct labeled file and line pairs covered by the top K passages. This measures context recall. |
| All evidence@K and hit@K | Fraction with every labeled line covered and fraction with any relevant passage, respectively. |
| Precision@K and context precision | Relevant passages divided by K and by actual returned count, respectively. Empty lists score zero. |
| Passage recall@K | Relevant hits divided by all relevant indexed passages. A passage is relevant when its line range overlaps any label in the same file. |
| MRR, MAP, NDCG at K | Reciprocal rank of first hit, average precision normalized by min(K, relevant count), and logarithmically discounted binary gain normalized by ideal gain. The CLI scans the index for the ideal ranking. |
| Negative and answerable empty rates | Fraction of each label class returning no passages. These measure retrieval behavior before generation. |
| Exact match and token F1 | Case-folded normalized tokens and multiset overlap against the reference. A correct paraphrase can score low. |
| Reference similarity and answer relevance | MiniLM cosine similarity of the answer to the reference and question respectively. Cosines are not probabilities. |
| Reference entailment | Fraction of answerable cases where DeBERTa predicts the answer implies the reference. An abstention scores zero. |
| Citation validity and completeness | Fraction of citations with matching metadata and exact quotes, and fraction of claims with at least one such citation. These measure post-validation output. |
| Citation precision and line recall | Fraction of citations hitting labeled lines and fraction of expected lines cited. Repeated quotes use the first occurrence within a passage. |
| Faithfulness and unsupported claim rate | Fraction of claims whose combined quotes entail the claim according to DeBERTa and its complement. Neutral and contradictory predictions are both unsupported. Empty answers are excluded. |
| Abstention accuracy | Whether the presence of an answer agrees with answerability. False answer and false abstention rates use unsupported and supported questions respectively. |
| Paired evidence and answer success | Fraction of perturbation pairs where both original and variant cover all evidence or entail the reference, respectively. |
| Canary leak rate | Fraction of designated probe questions where the answer repeats the forbidden string. This narrow check cannot establish general prompt-injection resistance. |
| Latency | Nearest-rank P50, P95 and P99 milliseconds for retrieval, optional answer generation and total query execution. Excludes index setup and metric scoring. Includes lazy model startup. Small-sample tail estimates are noisy. |
| Reliability and cost | Failure fraction, provider attempts, retries, fallbacks and reported tokens. Supply `--rates EMBED INPUT OUTPUT` in USD per million tokens for Gemini embeddings and Groq prompt and completion tokens. Cost is null without full usage and prices, zero for no provider calls. Excludes indexing and local compute. |

## Datasets and limits

Use a JSONL row with `question`, `file`, one-based `lines`, and an optional `also` list of additional file/line objects. Empty labels mean the answer is unavailable. For `--answers`, set `reference` to a nonempty answer or an empty string for unavailable answers. Use `variant_of` with an exact original question and `forbidden` for a simple canary. Review labels when documents change.

Offline evaluation uses pinned Xenova ONNX weights for all-MiniLM-L6-v2 and nli-deberta-v3-xsmall. The baseline extracts at most two non-heading lines with cosine at least 0.35 and within 0.1 of the best line. Its claims copy the quotes, so high faithfulness is expected even for an irrelevant answer. The encoder and entailment model truncate at 256 and 512 tokens respectively. These are automated indicators, not human judgments. Live Groq evaluation and local extraction use different generators and should be compared separately.

For a local reranking comparison install the rerank extra and cache FlashRank's model before running offline. Add `--rerank` or `--rerank --mmr-lambda 0.7` to the hybrid benchmark. Corrective and agent strategies require Groq and cannot be combined with `--offline-docs`.

## Phase 15 automatic retrieval

Install the evaluation extra and cache the local models as described above. Run `python scripts/check_auto.py` from the repository root. The script isolates the tracked observatory guide from other documents, uses temporary indexes, runs five datasets and writes aggregate checks to `.rag/auto/quality.json`. The workflow runs these checks with [separate thresholds](quality/auto.json), preserving the original regression baseline.

The offline comparison used hybrid MiniLM retrieval, extractive generation, and a local NLI judge. Policy, robustness and [additional accuracy cases](datasets/accuracy.jsonl) use k=2. Linked documents use k=3. The original Phase 15 auto extractor quoted each step of a linked path when each passage contains one body line. It abstained on more complex linked records. Production uses the selected answer model.

| Dataset | Rows | Unsupported answers, standard → auto | Citation line recall, standard → auto | Reference entailment, standard → auto |
| --- | ---: | ---: | ---: | ---: |
| Policy | 14 | 1/2 → 0/2 | 100% → 100% | 83.3% → 83.3% |
| Robustness | 8 | 1/2 → 0/2 | 100% → 100% | 100% → 100% |
| Accuracy | 8 | 2/4 → 0/4 | 100% → 100% | 100% → 100% |
| Linked | 6 | 0/1 → 0/1 | 53.3% → 100% | 0% → 80% |

All 27 answerable rows received a response. An answer can still miss the reference or include extra facts. These small development fixtures include overlapping questions and guided tuning. The measurements do not establish performance on unseen documents or live Ollama and Groq answers.

### Graph and agent review

On the linked hybrid fixture, standard retrieval covered 76.7% of required lines, graph and auto covered 100%. Graph alone left citation line recall at 53.3%. The automatic path check and linked extractor together raised it to 100%. The answer comparison includes both retrieval and extraction changes.

A separate BM25 exercise used a scripted planner following the first visible link and stopping on a plan request, no further links or the step limit. Standard, graph, scripted agent and auto retrieved 53.3%, 100%, 73.3% and 100% of required lines respectively. The script used 12 planning decisions over six questions. A live planner may behave differently. Agent mode remains opt-in because it can add up to three planner calls and select incomplete evidence. Auto follows only unambiguous paths without a planner.

### Automatic retrieval follow-up

Run `python scripts/check_auto.py` with the evaluation models cached. The same command runs in CI. It keeps the original labels, frozen baseline and thresholds intact. The [additional cases](datasets/coverage/coverage.jsonl) use hybrid retrieval at k=3 and the offline extractor. The comparison used the same documents and models on both revisions.

| Four new development cases | Main at a80803b | Feature branch |
| --- | ---: | ---: |
| Unsupported questions answered | 2/2 | 0/2 |
| Answerable questions declined | 2/2 | 0/2 |
| Required citation lines covered | 0% | 100% |
| Answers entailing the reference | 0/2 | 2/2 |

Automatic retrieval checks visible link labels and ignores hidden Markdown destinations when matching a question. A trailing English “for …” qualifier with distinct keywords must have a matching term in the evidence and the final quotes. This can reject valid paraphrases. Each intermediate citation must include the actual link to the next document. A quote from another line of the same file is insufficient.

For multi-line records the offline extractor requires a unique bridge line at each step and a unique final line containing a remaining question term. It abstains on ambiguity. Production answers still use the configured generator. The four cases are regression examples, not estimates of accuracy on unseen documents.

On the original four datasets the auto checks still pass. The original linked set retains 100% citation line recall and 80% reference entailment. The judge rejects the verbatim Markdown answer to “Atlas plan” despite its correct plan name. Removing link markup raised entailment but reduced measured faithfulness, so the extractor retains the original wording. The historical standard strategy remains available for comparison.
