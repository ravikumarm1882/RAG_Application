# Intelligent local model routing

Available in DocGems v1.19.1 for Private AI. Existing policies continue using the configured answer model until a super admin enables routing. No new API key, environment variable, database migration or reindex is required for routing.

## Set up the server

1. In **Admin → Local models**, refresh the inventory. Review model sources, license terms and full installed digests before approval. Use Test to check the service. Approve only models suitable for processing every user's text.
2. Choose an answer default. Enable **Automatic routing**. One approved model works, but switching and retry need two eligible models.
3. Leave task preferences on Automatic initially. If a smaller model reliably handles facts, select it for Quick. Choose a model tested in your users' languages for Multilingual. A task preference outranks automatic scoring when eligible and estimated to fit.
4. Enable **Allow one retry** for resilience or disable it to limit latency. Enable **Let users choose** only if sharing approved model names and allowing manual memory-intensive requests is acceptable.
5. Save and refresh. Review the resource estimates and test a representative question per task. Disable Automatic routing and save to restore fixed generation. Existing requests may finish.

## Ask a question

Open **Customize answer → Local model** in signed-in chat. Automatic is the default. A manual choice applies to one new question, bypasses memory estimates and disables fallback. Retries and follow-ups use automatic routing. If the selector is absent, the server may have disabled selection or have no approved models available. Reload after a policy change. Direct quotes can answer a question without calling any model.

Quick, Balanced and Deep Research still control retrieval and verification. The router chooses a text model separately. Translation, non-English output preferences and non-ASCII letters are multilingual hints. Comparison cues then summary cues take priority over the mode. Balanced recognizes short factual questions and long or multipart requests. These rules can misclassify names or languages. Document tools use their task and output language. Images use the vision default. Embedding and search settings are unchanged.

## How selection works

Only locally installed completion models matching approved digests qualify. The router estimates a footprint of installed size plus 1 GiB. It excludes known sizes above available RAM unless they fit free GPU memory or Ollama reports the same digest loaded. Unknown sizes rank behind known sizes by default. Windows and Linux report available RAM where supported. NVIDIA free memory uses the largest single device reported by nvidia-smi, sampled at most about every ten seconds. Missing readings leave the corresponding check unavailable.

After a task preference, automatic selection favors GPU fit. Quick favors small models. Balanced normally prefers the answer default and favors smaller models on hosts with at most four logical CPUs and no reported free GPU memory. Deep Research and specialized tasks favor larger models. Size is a heuristic for capability. Ollama controls execution and actual allocations. Concurrent requests, context length and quantization can change memory needs.

An automatic chat call can retry once on a service or structured response failure within the request deadline. The backup must still match its digest and the saved policy. Cancellation, exhausted deadlines and valid empty evidence results do not trigger a second attempt. If none fit, free memory or approve a smaller model. A changed digest requires fresh review. No cloud provider is used.

## API and verification

The [server policy](LOCAL_MODELS.md) accepts an optional `routing` object. Include all settings when replacing the policy. Example fragment for an approved tag follows.

```json
{"routing":{"enabled":true,"fallback":true,"allow_selection":false,"preferred":{"quick":"qwen2.5:3b"}}}
```

Preference keys are `quick`, `balanced`, `deep`, `compare`, `summary` and `multilingual`. Omit a key for automatic selection. Signed-in Private AI accounts can read `GET /v1/models` for selectable names. Send an optional `local_model` to `POST /v1/ask` or an ask action on `POST /v1/chats/send`. With selection disabled the list is empty. Refresh stale choices after a 422 response. CLI questions use automatic task selection when enabled.

Run `python -m unittest tests.test_routing` for simulated device and failure cases. Compare fixed and automatic runs with the same corpus and questions. Record cold and warm latency, fallback counts, first token time, memory use, grounded answer accuracy and abstentions per task. Keep fixed generation if quality or response time regresses.
