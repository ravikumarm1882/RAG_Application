# Workspace answer defaults

Sign in to a Private AI deployment with Supabase. Select a workspace and open **Workspace answer defaults**. Each **Inherit** option shows your saved profile value. Pick only the settings that should differ here, then choose **Save workspace defaults**.

For example, keep **Balanced** in My profile. In a contracts workspace, choose **Deep Research** and **Review** for the template. Leave language on **Inherit**. A later change to your profile language follows you into contracts, while its research depth and template stay fixed.

## Which choice wins?

For each setting, DocGems uses a choice for the current question first, then a workspace override, then your profile, then the application default. **Automatic** is an explicit choice. If your profile requests tables, choosing Automatic for format lets DocGems pick a format in this workspace. Choosing Inherit instead requests tables.

| Setting | When to change it |
| --- | --- |
| Answer mode | Choose Quick for simple lookups or Deep Research for comparisons. |
| Search method | Try Keyword for identifiers, Semantic for paraphrases or Hybrid for both. |
| Length and tone | Request a short briefing or a detailed technical explanation. |
| Language | Request English, Hindi or Telugu. Source quotes stay verbatim and model language support varies. |
| Format | Request bullets, paragraphs, a table or steps. |
| Audience, template and section | Tailor the explanation or emphasize evidence for a specific task. |

Use **Customize answer** or the chat mode selector for one question. Saved replies stay unchanged. Retrying a reply uses its recorded options when available. Workspace instructions and selected file limits still apply. Source evidence takes priority over writing requests.

## Change or remove an override

Select **Inherit** on one control or **Inherit all** for the entire workspace. Save to apply. Resetting My profile preserves explicit workspace choices. If another tab saved first, copy any edits you need, then choose **Reload preferences**. Reloading discards unsaved edits in both forms.

These defaults belong to your account and workspace ID. Renaming a workspace preserves them. A workspace ZIP excludes them, so importing one starts with inherited settings. Personal exports include them. Appearance, reader settings, temporary replies, personal instructions and privacy controls stay account-wide.

## API and deployment

Use the signed-in session and the same origin and account headers as [personal preferences](ACCOUNTS.md). Send `X-DocGems-Workspace` with the canonical workspace UUID or `default`. Read `GET /v1/preferences` for the personal preferences, selected workspace, explicit overrides and shared version. Send JSON to `POST /v1/preferences/workspace` with the version you just read.

```json
{"version": 3, "overrides": {"answer_mode": "deep", "template": "review", "format": "auto"}}
```

Each save replaces that workspace's override set. Omit inherited fields. Send an empty overrides object to clear all. Allowed fields are `answer_mode`, `search`, `length`, `tone`, `language`, `format`, `audience`, `template` and `section`. A stale version returns 409. Invalid fields or values return 422. Unknown workspaces return 404.

Use migration 011 and the existing database encryption configuration. No new environment variables, migration or reindex are required. Back up preferences before upgrading. Upgrade all workers together because older versions validate stored preferences strictly and cannot read the new workspace map.
