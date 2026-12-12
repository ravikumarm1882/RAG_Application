# RAG evaluation

The CLI saves one JSON array and one aggregate CSV per invocation. It updates both files after each completed mode. JSON contains per-question rankings, evidence misses, scores, usage, timings, references, generated claims and citations when applicable. CSV has one row per configuration. The run folder includes UTC time and a unique suffix. Git ignores the default location.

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
