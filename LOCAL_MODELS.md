# Managing Private AI models

Open **Admin portal → Local models** on a Private AI server with Supabase sign-in. Administrators can inspect models and health. A super admin who signed in within the last 15 minutes can test models and save changes. Sign in again if that window expires. In development or standalone API mode, use the existing environment settings.

## First setup

1. Start Ollama on the server. On Windows run `./Start-DocGemsOllama.ps1` in PowerShell. Keep the terminal open. This launcher uses loopback and disables Ollama cloud features. Install models using your trusted server setup.
2. Open **Local models**. The panel requests the installed tags and inspects their capabilities. Review the name, size on disk, digest prefix and supported tasks. Refresh dashboard repeats discovery and discards unsaved edits.
3. Select **Test** to check a local completion model before approving it. DocGems sends only “Reply with OK.” and reports elapsed time if the service returns text. Model loading can take time and memory. The test does not assess answer quality or exercise image input.
4. Approve the models you trust. Choose **Answer generation** and optionally **Image analysis**. Vision requires completion and vision support. Set either to **Disabled** to turn off that use. Clearing a checkbox can reset the selected default. Review both defaults before saving.
5. Review **Document embeddings**. Keep the current model unless you plan to rebuild indexes. Choose **Save model settings** and confirm the server-wide change.

## What changes after saving

Before the first save, DocGems uses `OLLAMA_MODEL`, `OLLAMA_VISION_MODEL` and `LOCAL_EMBEDDING_MODEL`. The first save creates `.rag/model-policy.json` under the server working directory. Approved Ollama tags are tied to their full installed digests. A missing, replaced or disabled model cannot serve managed inference. Inspect replacements and approve them explicitly. There is no automatic cloud fallback.

New model calls use the saved generation and vision defaults. In-flight calls can finish. Approving additional models makes them eligible for selection. Enable [local routing](MODEL_ROUTING.md) to choose among approved text models by task and available memory. Disabling a model in DocGems does not uninstall it or control other Ollama clients.

Embedding models use pinned local CPU files, separate from Ollama. To install a missing model, run one of these commands on the server with the local dependencies installed.

```powershell
python -m rag_training.install_model bge-small-en-v1.5
python -m rag_training.install_model e5-small-v2
```

Changing the embedding default validates the files and stages the selection. Schedule downtime, back up the server, restart DocGems and reindex each workspace. The active and saved models can differ until restart. Existing indexes reject a different embedding identifier even when vector dimensions match. No database migration or new environment setting is required.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Ollama offline | Start the service and refresh. Check that `OLLAMA_BASE_URL` uses HTTP on localhost or 127.0.0.1 with the correct port. |
| Missing or unavailable model | Check the Ollama model directory, tag and digest. Refresh and review approvals. Use matching passages while generation is unavailable. |
| Capabilities unavailable | Check local Ollama support for model inspection. Slow responses can exhaust the discovery time budget. Refresh before changing approvals. |
| No usable response | Check memory, service logs and whether the model supports chat. Retry with a smaller installed model. |
| Settings changed | Another save advanced the revision. Refresh and review the current choices. |
| Index mismatch | Reindex each affected workspace with the active embedding model. |

## Operator notes

Use a single API worker and a persistent working directory. Restrict write access to the model directory, policy and local Ollama service. Keep Ollama cloud features disabled. Back up the policy alongside server data. Other processes launched from the same directory can share it. To restore environment defaults, stop the service, move the policy to a secure backup location and restart. Review the environment defaults first. Reindex if the active embedding identifier changed.

The portal uses `GET /admin/models` for on-demand health, `POST /admin/models/test` with a model name for a fixed diagnostic and `POST /admin/models` to replace the approved digest map and defaults at the current revision. Writes require the signed-in account header and same-origin JSON. The portal does not accept arbitrary prompts, service URLs or download commands. Model discovery is refreshed on demand. It does not provide background alerts.
