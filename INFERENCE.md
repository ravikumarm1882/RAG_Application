# Private AI inference controls

DocGems v1.19.5 limits simultaneous Ollama generation calls in each server process. Text and image analysis share capacity. A request holds its slot across approved local model retries. Matching passages, embeddings, model management probes and external providers do not use this pool.

If chat reports that DocGems is busy, wait a moment and retry. For a text lookup, try Matching passages. API clients receiving HTTP 503 with Retry-After should wait at least the indicated seconds before retrying. A query deadline can expire sooner than the configured queue wait.

## Optional server settings

Set integers in the server .env and restart all workers. Existing deployments need no migration or reindex.

| Variable | Default | Range | Effect |
| --- | ---: | ---: | --- |
| DOCGEMS_INFERENCE_SLOTS | 1 | 1 to 32 | Maximum concurrent local generation calls per process |
| DOCGEMS_INFERENCE_WAIT_MS | 2000 | 0 to 60000 | Maximum slot wait in milliseconds. Zero tries immediately |
| DOCGEMS_OUTPUT_TOKENS | 2048 | 128 to 2048 | Per-call output ceiling. Low values can truncate structured answers, which DocGems rejects |
| DOCGEMS_KEEP_ALIVE_MINUTES | 5 | 0 to 60 | How long Ollama should retain the model. Zero requests immediate unloading and can slow subsequent calls |

Start with one slot on memory-limited hosts. Two processes with two slots each can submit four calls. The API admission limit and Ollama's own scheduler still apply. A client disconnect or timeout does not guarantee immediate release of GPU memory.

## Measuring capacity

Run `python -m scripts.inference_load` for eight concurrent synthetic calls with 40 ms of simulated work each. CI stores the results in inference-load.json. This exercises queueing without measuring a real model.

Before increasing slots, repeat representative questions with one and two concurrent clients. Compare peak RAM and VRAM, busy responses, response time and correct citations. Request metrics accumulate inference_wait_ms for slot acquisition and inference_ms for admitted work including routing and retries. ttft_ms measures streamed time to first content after dispatch. inference_busy counts capacity timeouts. These timings overlap generation time. Avoid adding them together. Reduce slots if memory pressure or tail latency rises.
