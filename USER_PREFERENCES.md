# Personalize Private AI

In Private AI, set **Search method** to **Hybrid** for [selective ranking](ADVANCED_RETRIEVAL.md) in both passage searches and answers. Automatic uses Hybrid for answers and Keyword for ordinary passage searches.

Sign in to DocGems and open **My profile → Private AI preferences**. Expand **User guide** there for a quick walkthrough. These settings are available for signed-in Supabase accounts on Private AI deployments. They follow your account across workspaces. No provider key, download or reindex is required.

## Try it in two minutes

1. Choose **Hybrid**, **Short** and **Simple** for a quick overview of a policy.
2. Select **Save preferences**. Ask a new question such as “Which expenses need approval?”
3. Open the cited filename below the answer to check the original wording. Switch to **Keyword** to look for an exact term such as a policy identifier.
4. For a longer explanation, try **Detailed** and **Technical**. Set an answer language if you prefer. Reopen the profile to adjust choices at any time.

## Choose your defaults

[Workspace answer defaults](WORKSPACE_PREFERENCES.md) can override individual profile choices. Resetting your profile preserves these overrides. Use Inherit all and save inside a workspace to remove them.

Open [Appearance](ACCESSIBILITY.md) for account-wide display settings and keyboard help. Answer background can follow the theme or keep an independent color. Temporary chat applies to one thread. Temporary replies in My profile applies across workspaces.

New in v1.18.2, [Customize answer](ANSWER_CUSTOMIZATION.md) overrides individual choices for one question. Select a saved audience, reusable template and section focus in My profile.

Choose a [default answer mode](ANSWER_MODES.md) or override it for the next question in chat. This control appears for **Answer with citations**. Selecting **Matching passages** leaves your saved choice intact.

| Setting | How to choose |
|---|---|
| Default answer mode | Quick for focused lookups, Balanced for everyday questions, Deep Research for a broader review with stricter verification. Defaults to Balanced. |
| Search method | Automatic in chat uses hybrid search for private answers and starter questions, and keyword search for ordinary passage lookups. Hybrid combines keyword and semantic results. Semantic favors similar meaning. Keyword uses word matches. |
| Answer length | Automatic, Short, Medium, Detailed or Comprehensive. |
| Tone | Automatic, Professional, Simple, Technical, Friendly or Academic. |
| Answer format | Automatic, Bullets, Paragraphs, Table or Steps. Each claim keeps its citations. |
| Audience | Automatic, Beginner, Intermediate or Expert. |
| Template | Automatic, Briefing, Study or Review. |
| Section focus | Automatic, Summary, Findings or Recommendations supported by the document. |
| Answer language | Automatic, English, Hindi or Telugu. The model may vary in fluency. Quotes stay in their original language. This setting does not translate your search or change the embedding model. |
| Personal instructions | Add up to 1,000 characters of writing guidance. For example, “Expand acronyms the first time you use them.” Avoid secrets. Requires database encryption. |
| Chat text size | Standard, Large or Extra large changes the text of questions and answers. |
| Answer background | Light, Dark or Use device setting applies to answer cards. Other screens keep their usual appearance. |
| Source excerpts | Expanded opens cited quotes automatically. Collapsed keeps them one click away. |
| Temporary replies | Skip saving new chat messages until you turn the setting off. Usage still counts. Replies can remain visible in the open tab. |

Writing choices are requests to the local model. They cannot override evidence requirements. Extractive mode returns source lines verbatim, so writing choices may have no effect. Workspace instructions still apply. Selected files still limit the search. Existing replies are never regenerated when you save.

## History and privacy

Temporary replies do not delete earlier messages or change the retention period. Under **My profile → Privacy and security**, you can turn off history entirely, review retention, manage sessions or request a personal export. Turning temporary replies off cannot override disabled history. To keep temporary content off a shared screen, leave the chat or close the tab.

Personal preferences, including instructions, are included in the password-protected account export. Workspace ZIP files do not include these personal preferences. Deleting the account removes the preferences. A reset restores defaults, including turning off temporary replies. It leaves history policy, workspace instructions and existing documents untouched.

## Troubleshooting

- **Another session saved changes** means a newer version exists. Copy any unsaved text you want to keep, select **Reload preferences**, and reapply your edits.
- **Instructions unavailable** means the administrator has not enabled database encryption. Other choices are still available.
- **Panel missing** means you should check that you are signed in and using Private AI. A deployment administrator can verify the [upgrade steps](ACCOUNTS.md).
- **Preferences unavailable** means you can retry with Reload preferences. If it persists, ask the administrator to verify migration 011 and the database configuration.
