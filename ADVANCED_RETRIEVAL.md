# Advanced hybrid retrieval in v1.19.2

[Multi-document comparisons](MULTI_DOCUMENT.md) use separate scoped searches for two to six selected files, then alternate sources to prevent one file from occupying every result.

## Using search

Open **My profile → Private AI preferences → Search method** and select **Hybrid** to use keyword and semantic search for both answers and passage searches. Check workspace preferences if they override the profile. Automatic already uses Hybrid for answers and Keyword for ordinary passage searches.

- Ask `Where are the rules for PX-410?` with the complete identifier. The ranker distinguishes a hyphenated code from nearby words or longer codes.
- Ask `What is the "return period"?` to favor the exact phrase. Quotes boost a match when available. They do not exclude other evidence.
- Choose **Matching passages** and press **Send** to inspect the sources. Select documents first to restrict the search.
- Quick answers skip the extra ranking. Balanced and Deep Research retain their existing context limits and citation checks. Keyword and Semantic remain independent options.

This applies to Private AI with the automatic retrieval strategy, including signed-in workspaces. No new setting, migration, model download or reindex is required for application use.

## Ranking and limits

Hybrid search first fuses vector and keyword results from the selected files. For a requested depth k, the new stage normally asks for twice k candidates, with a minimum of 8 and a cap of 24. Larger requested depths and preconfigured reranker pools are respected.

The stage checks visible text and section headings for up to six literal phrases or compound identifiers, then compares normalized term coverage. It leaves the order alone for simple single terms, a complete first match, or no stronger match. Otherwise literal matches take priority, with normalized coverage and the original ranking weighted 60% and 40% within ties. The shortlist retains at most k + 4 passages for any existing scoring or diversity step. Only k results are returned. Subsequent graph traversal and answer verification can still change which sources appear.

This cannot recover a passage outside the candidate pool. It does not guarantee that a retrieved passage answers the question. The trace event `adaptive_rank` records counts only.

## Reproducing the comparison

Install the project's evaluation extras and cache the pinned evaluation models with `python -m rag_training.local_eval`. In Private AI run `python -m scripts.recall --check`. CI saves the JSON report as `hybrid-recall.json` in the RAG quality artifact. The comparison uses temporary indexes, the tracked observatory sample, bundled linked and coverage fixtures, and 16 generated files with closely related codes or phrases. It never scans the user's document directory.

Both runs use the same MiniLM embeddings, automatic strategy and top-k limits. The baseline disables the new candidate expansion and ranking. Each variant warms the query cache before five timed passes. Times below are median per-pass p95 retrieval times on a local Windows machine. Ranking time is included. Generation is excluded.

| Fixture | Questions | k | Evidence line recall, baseline → new | MRR, baseline → new | Reranked queries | Warm p95 ms, baseline → new |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Policy | 30 | 2 | 100% → 100% | 0.977 → 1.000 | 2 | 2.07 → 2.46 |
| Linked documents | 6 | 3 | 100% → 100% | 1 → 1 | 0 | 2.51 → 1.82 |
| Multi-source coverage | 4 | 3 | 100% → 100% | 1 → 1 | 0 | 1.59 → 1.06 |
| Synthetic codes and phrases | 8 | 2 | 0% → 100% | 0 → 1 | 8 | 2.05 → 1.77 |

Recall measures the fraction of annotated lines found for answerable questions. MRR averages the reciprocal rank of the first correct passage. All 11 unanswerable questions still returned search candidates in both variants, so answer verification remains necessary. The CI check rejects a drop in line recall, passage recall or complete evidence coverage per fixture and requires all synthetic answers to be retrieved.

Mean ranking time on the policy sample increased from 0.010 to 0.184 ms. These small warmed samples are sensitive to system load. They do not establish a production latency improvement or a change in generated answer quality. The separate synthetic HNSW check measured 0.963 recall@10 against exact search on 5,000 vectors.
