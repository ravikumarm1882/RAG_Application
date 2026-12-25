# Customize a Private AI answer

## Choose your layout

1. Open chat, select **Answer with citations** and choose an answer mode.
2. Expand **Customize answer**. For a comparison, try **Table** and **Review**. For a tutorial, try **Steps**, **Beginner** and **Study**.
3. Submit the question. Your one-question choices clear after sending. To keep them across workspaces, use **My profile → Private AI preferences** in a signed-in account.
4. Select a numbered reference to open the source. Check the original wording before relying on a conclusion.

**Default** uses the saved [workspace choice](WORKSPACE_PREFERENCES.md) or inherits your profile. **Automatic** removes that particular instruction for the next answer. Search method, answer mode, file selection and writing choices are independent.

| Control | Options and behavior |
|---|---|
| Length | Short, Medium, Detailed or Comprehensive. A specific length overrides the mode's suggestion. |
| Tone | Professional, Simple, Technical, Friendly or Academic. |
| Format | Paragraphs, Bullets, Steps or Table. Steps number claims in response order. A table pairs each finding with evidence. |
| Language | English, Hindi or Telugu. These are requests to the installed model. Quotes and direct evidence remain in their source language. |
| Audience | Beginner, Intermediate or Expert adjusts the requested level of explanation. |
| Instruction template | Briefing emphasizes findings, Study explains terms and Review focuses on requirements, deadlines and exceptions. These built-in templates are reusable across questions. |
| Section focus | Choose Summary, Findings or Recommendations. Recommendations must be present in the source. |

Writing guidance cannot create evidence. The reader supports headings, bold, italic, inline code and simple lists. It displays HTML and unsupported syntax as text. Choose Table to create a structured table from cited claims.

## Reuse an answer

- **Copy answer** copies original claims and references. **Copy table** copies tab-separated findings and evidence. Clipboard access requires browser permission.
- **Regenerate** repeats a question. **Simplify** requests short, simple wording for beginners. **More detail** requests a comprehensive answer. Each uses the usual question allowance and appends a new response. Your draft stays in place.
- New Private AI turns retain the original filenames, mode, search method and structured style choices. Retries read the current workspace index and current personal and workspace instructions. A changed or deleted document can affect results. An originally unrestricted question still searches the whole workspace.
- A temporary reply remains temporary when retried. Existing history restrictions still apply. Older saved turns without selection metadata require confirmation to retry with the current selection.

## Limits and examples

Try “Compare monthly prices of Starter and Pro” or “Compare Starter and Pro by monthly prices and support response times.” The direct comparison check recognizes explicit English subject pairs, monthly currency rates and response durations on subject-led lines. A missing side or ambiguous match can cause abstention. A clear “When … reported?” question can return a source line containing a matching reporting deadline. These checks examine only retrieved evidence. They do not establish completeness across a whole library. Other questions follow normal generation and citation validation.

If the model cannot reliably answer in your selected language, the reader flags missing Hindi or Telugu script. This check cannot judge translation accuracy. See [evaluation results](LATENCY.md).

## Private API example

Send this JSON to `POST /v1/ask` with the deployment's normal authentication. For `POST /v1/chats/send`, include `"action": "ask"` as well.

```json
{
  "question": "Compare monthly prices of Starter and Pro.",
  "answer_mode": "deep",
  "presentation": {
    "format": "table",
    "tone": "professional",
    "audience": "intermediate",
    "length": "medium",
    "language": "English",
    "template": "review",
    "section": "findings"
  }
}
```

Omitted presentation fields inherit personal preferences. API answers retain structured claims and citations. The browser renders the layout. The chat response includes replay settings without credentials or personal instruction text. See [account setup](ACCOUNTS.md) for the complete preference save workflow.
