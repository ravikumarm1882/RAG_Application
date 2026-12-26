# Local latency measurements

The [v1.19.3 comparison benchmark](MULTI_DOCUMENT.md) reports table construction time separately. Natural-language comparison can issue up to six scoped searches and should be timed separately from pooled search.

See [v1.19.2 paired retrieval measurements](ADVANCED_RETRIEVAL.md) for selective ranking costs. Measurements cover warmed retrieval only and exclude generation.

## v1.18.2 customization checks · December 24, 2026

With local BGE, run `python -m scripts.latency --answer-mode deep --answer-start 9 --answers 5`. All three answerable cases matched all expected citation starts, including monthly prices and incident reporting. Both unsupported cases abstained. Reference token F1 averaged 0.493. Mean total time was 8 ms on these five cases. These specific requests used direct source lines or abstained without model inference. This result does not predict general chat latency.

With Qwen 2.5 3B, `python -m scripts.check_customization` tested a single English passage and core-hours question in three requested answer languages. All three returned verified quotations. English took 24.65 seconds, Hindi 13.43 and Telugu 8.01. Only English used the requested script. The reader warns when Hindi or Telugu script is absent. These observations do not establish multilingual quality.

## v1.18.1 answer modes · December 21, 2026

Run from the repository root with local BGE and Ollama Qwen 2.5 3B available. Use the default generative path with `DOCGEMS_EXTRACTIVE=0`. The following commands use an isolated copy of observatory.md.

```powershell
foreach ($profile in 'quick','balanced','deep') {
    python -m scripts.latency --answer-mode $profile --answers 3
}
python -m scripts.latency --answer-mode deep --answer-start 9 --answers 5
```

Each profile retrieved all required lines on all 12 answerable questions in the 14-question set. The fixture has only four chunks. The first three questions test simple facts and use the actual local model. All times are means. Retrieval includes ranking. Request TTFT estimates the time to the first nonempty model content, before final citation validation.

| Mode | Retrieval | Ranking | Request TTFT | Total | Reference token F1 | All expected citation starts |
|---|---:|---:|---:|---:|---:|---:|
| Quick | 15.2 ms | 0.01 ms | 4.06 s | 11.76 s | 0.397 | 3/3 |
| Balanced | 18.5 ms | 0.09 ms | 9.30 s | 16.17 s | 0.514 | 3/3 |
| Deep Research | 16.0 ms | 0.60 ms | 5.82 s | 10.70 s | 0.440 | 2/3 |

These runs used a shared CPU and sequential model requests. Warmup, prompt reuse and abstentions affect latency. Deep Research abstained on the remote-work approval question. Do not infer a speed ranking from this sample.

In the additional five-case Deep Research run, the support comparison cited both expected lines. The pricing comparison did not match every expected citation start, and the model abstained on incident reporting. Both unsupported questions were correctly declined. Token F1 measures word overlap. Exact citation starts can miss quotes spanning multiple lines. Neither metric alone guarantees answer correctness.

## Earlier retrieval benchmark

Run from the repository root with the local embedding and FlashRank models installed. The answer run also needs a running local Ollama server and qwen2.5:3b. Set OLLAMA_BASE_URL for a custom loopback port. The scripts use process environment variables and a temporary index of docs/observatory.md only.

```powershell
python -m scripts.latency --uncached --candidates 3
python -m scripts.latency --candidates 3
$env:DOCGEMS_EXTRACTIVE='1'
python -m scripts.latency --answers 14 --candidates 3
Remove-Item Env:DOCGEMS_EXTRACTIVE
python -m pip install -e ".[hnsw]"
$env:OPENBLAS_NUM_THREADS='1'
python -m scripts.vector_latency
```

## Results on December 20, 2026

Means over 14 golden questions, four chunks, BGE small, hybrid retrieval and MiniLM reranking. The reranker is warmed before timing. Each first lookup is followed by an immediate repeat. Both runs retrieved every expected evidence line in the top three for all 12 answerable cases. MRR was 1.0.

| Retrieval only | Search including embedding | Ranking | First lookup | Repeat |
|---|---:|---:|---:|---:|
| Caches disabled | 33.42 ms | 135.41 ms | 168.95 ms | 157.39 ms |
| Caches enabled | 14.24 ms | 90.44 ms | 104.79 ms | 1.62 ms |

These are separate local runs with variable CPU load. First-pass ranking uses the same model, so timing variation cannot be attributed solely to caching. The uncached control disables existing caches too. Use candidate_k or --candidate-k to bound the reranking pool, which is always at least top_k. The benchmark uses three candidates instead of the general default of 20.

In a separate 14-question run with optional extractive answers, retrieval averaged 373 ms including 339 ms of ranking. Generation averaged 2,377 ms. First nonempty model content arrived after 1,468 ms of inference, about 1,841 ms from request start. Mean total time was 2,750 ms. Ollama streams internally. The application waits for completed, validated claims before displaying answers.

Reference token F1 averaged 0.516 on answerable questions. Exact citation starts covered all required lines for 11 of 12 answers. Both unsupported questions received abstentions. The monthly price comparison selected incorrect evidence despite full retrieval. Token overlap is only a relevance proxy. The initial pre-change run averaged 17.73 s on just the first three questions with no accepted claims. It used different context and model warmup conditions and cannot establish a general speedup.

## Controls and tradeoffs

- The default cached path reuses an in-memory vector matrix and BM25 postings per store for newly published generations up to 5,000 chunks. Older manifests without a count use embedded Qdrant until republished. File filters restrict dense candidates and BM25 statistics. A generation change invalidates the snapshot. Set cache_size=0 to bypass acceleration.
- DOCGEMS_HNSW=1 enables the optional Faiss backend with caching, including for older manifests. Unfiltered queries use HNSW at 1,000 chunks or more. Filtered queries remain exact. Each store builds its graph on first search and retains the corpus in memory. Allow RAM and first-request time for that build. A synthetic run with 5,000 normalized 384-dimensional vectors and 100 queries measured 2.24 s build, 1.40 ms exact versus 0.93 ms HNSW, and 96.3% recall@10 against exact search. Graph construction can vary. Check recall on your own corpus before enabling.
- DOCGEMS_EXTRACTIVE=1 changes private answers to verbatim lines selected by the local model. It uses the first passage for simple questions and two line selections across retrieved passages for recognized English comparison terms. Keep it off for general synthesis, multi-hop tasks and complex comparisons. The default generator and cloud behavior remain available.
