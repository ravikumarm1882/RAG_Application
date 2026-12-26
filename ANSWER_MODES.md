# Private AI answer modes

[Answer verification](ANSWER_VERIFICATION.md) explains omitted claims in Quick and Balanced modes. Deep Research withholds partially supported answers. Check the displayed reason and inspect the original evidence.

Private AI comparison questions with two to six selected files [retrieve across each file](MULTI_DOCUMENT.md) and require citations from all selections. Use Deep Research for more context. A six-file comparison may show up to six related excerpts if the answer is withheld.

Balanced and Deep Research can [prioritize quoted phrases and identifiers](ADVANCED_RETRIEVAL.md) in Hybrid searches before comparison or diversity ranking. Quick skips this step. File selection still limits the search.

[Local model routing](MODEL_ROUTING.md) can use the answer mode as a task hint. A one-question model choice changes generation only. Retrieval depth and evidence checks still follow the answer mode.

Use [Customize answer](ANSWER_CUSTOMIZATION.md) to choose a layout independently of depth. Supported direct comparisons and reporting deadlines can use exact retrieved lines without invoking Ollama. Generation timings are absent on these requests.

If automatic routing cannot fit a model in memory or a cited answer cannot be verified, signed-in Private AI chat may display up to three matching excerpts from the same search. These are source text for review. They are saved and exported with the turn under the same chat history settings. No second search or model request is needed. An empty passage search has a separate message. Choose **Matching passages** and press **Send** for a fresh search. Regenerate, Simplify and More detail always request answers.

Automatic retrieval ignores introductory phrases like "Ge me" and trailing phrases like "from the document" when a concrete subject remains. The original wording is preserved in chat. File selection, numerical and citation checks still apply.

Use **Answer with citations** in chat. Choose a mode above Send. That choice applies to the next question. Chat then returns to your saved default, even when you cancel a request. **Matching passages** uses the normal workspace search settings without generating an answer.

To save a default across workspaces, sign in and open **My profile → Private AI preferences → Default answer mode**. Save your changes. Use [Workspace answer defaults](WORKSPACE_PREFERENCES.md) to choose a different mode in one workspace. Explicit workspace choices survive a profile reset. Existing users start with Balanced. Resetting personal preferences restores Balanced and clears other personal choices too.

| Choose | Good for | What changes |
|---|---|---|
| Quick | “When are core hours?” | Searches up to three passages and requests a brief answer. For a single clear match it can send just the first passage to the local model. |
| Balanced | “How does our leave policy work?” | Uses the workspace passage count, six by default. For comparisons and multi-part questions it can reorder additional candidates. |
| Deep Research | “Compare the support commitments across these contracts.” | Doubles the workspace passage count up to 12. Ranks up to 24 candidates, favors distinct evidence and withholds the answer if any generated claim fails validation. |

## Get better results

- Select the relevant files before asking a comparison question. All three modes respect this selection. Deep Research only searches indexed documents. It does not browse the internet.
- Use the **Search method** setting to choose keyword, semantic or hybrid search independently of answer mode. Automatic in private chat combines keywords and meaning for answers.
- Explicit answer length settings take priority over a mode's suggested length. Language and tone remain requests to your installed model. An administrator's experimental extractive setting limits output to source lines.
- Expand the citations and check the original text. Deeper retrieval cannot guarantee a complete comparison. If verification fails, try asking one question at a time or use Matching passages to inspect the source.
- Quick can omit context. Use Balanced or Deep Research for exceptions, linked facts or conflicting passages. Very long passages and personal instructions can reduce the remaining evidence budget.
- Each submitted question uses the normal account allowance. Modes do not change chat retention or enable external providers.

## API

Send a JSON body to `POST /v1/ask` using the existing authentication for the deployment.

```json
{
  "question": "Compare the refund terms in both contracts.",
  "mode": "hybrid",
  "answer_mode": "deep",
  "files": ["contract-a.pdf", "contract-b.pdf"]
}
```

Private AI accepts `quick`, `balanced` or `deep`. The same field works with `POST /v1/chats/send` when `action` is `ask`. Omit it to use the saved preference or Balanced. The optional `mode` field selects retrieval independently. Explicit values take precedence over the saved search method. Passage-only and external AI requests reject an explicit answer mode.

For persistent preferences, read the current version and complete settings before changing `preferences.answer_mode`. See the [account API instructions](ACCOUNTS.md#private-ai-preferences).

## Operator notes

Upgrade from v1.18.0 by restarting the application with the new code. Supabase installations still require migration 011. Existing preference records acquire the Balanced default on read. No new migration, model, API key, index rebuild or environment change is required.

The local profiles budget approximately 6,000, 12,000 and 18,000 serialized input bytes for Quick, Balanced and Deep Research respectively. These are byte targets, not token guarantees. A single top-ranked passage can use up to 18,000 bytes including the question and instructions. Longer inputs cause abstention. Linked evidence is kept together or withheld. The model context window and output limits still apply.

See [measurements](LATENCY.md) and [all personal preferences](USER_PREFERENCES.md).
