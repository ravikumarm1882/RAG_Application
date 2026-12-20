# Local latency measurements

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
