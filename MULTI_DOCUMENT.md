# Comparing documents in DocGems v1.19.3

[Answer verification](ANSWER_VERIFICATION.md) checks opposing rules within each source independently. Differences across files can appear as separate direct quotes. Missing citations for any selected file block the comparison.

## Attach and ask

1. Sign in, choose the workspace, then open **Chat with my docs**.
2. Choose **Attach files** or drop files into the chat. Remove unwanted files from the queue and press **Upload and attach**. Check the workspace and any replacement warning before confirming. Wait for indexing to finish. **Choose indexed files** lets you reuse existing files.
3. Check the filenames above the question. Removing a name deselects it. **Use all documents** clears the restriction.
4. Select two to six files, choose **Answer with citations**, then ask a comparison question such as *Compare annual leave across these policies*. Try Deep Research if the documents are long. Open the cited passages to check the wording and page numbers.

**Uploads persist in the active workspace, including in temporary chat.** Removing a selection, closing chat or disabling conversation history does not delete a document. Use Manage my documents to delete it. Existing upload, storage and version limits apply. Use the library for uploads to another workspace.

## Compare without generating an answer

Expand **Compare documents** in chat. Leave the optional filter empty or enter a phrase such as *annual leave*. Choose **Compare side by side** to see shared fields, different terms and fields found in only one file. Choose **Find conflicts** for a narrower review. Each run uses one question in a signed-in workspace. The table is local and separate from saved chat history.

For example, compare these lines in two text files.

| Topic | Policy A | Policy B | Interpretation |
| --- | --- | --- | --- |
| Annual leave | 18 days | 21 days | Possible conflict |
| Remote work | Allowed | Not allowed | Possible conflict |
| Waiting period | 2 weeks | 2 months | Different units. Check both sources. |
| Parking | Included | Not found | The extractor found no matching field in B. |

Use lines like `Annual leave: 18 days` or `Remote work is allowed`. Open **Found in** for the verbatim line. PDF references link to the source page. On a phone, scroll the table horizontally. **Download CSV** creates a spreadsheet-compatible file. **Print / Save PDF** opens the browser print dialog. Both include source references. Handle downloaded files as private data.

## Review a previous version

Open **Manage my documents → Previous versions → Compare with current** for a retained copy. The comparison shows added, removed and modified fields without restoring the old file. Edits to unstructured text may appear as a removal and an addition. Review compares extracted content, so layout, ordering and repeated identical lines may not appear. Reindex first if the current file changed outside DocGems.

## What the results mean

Private AI recognizes comparison cues such as *compare*, *versus*, *differences*, *across* and *conflicts*. For two to six explicitly selected files it retrieves within each file, interleaves the results, and checks that a generated comparison cites every selected file. The model selects one source line per file. DocGems presents the original wording with each filename. Figures may differ between files, but contradictory amounts within a source can still block a comparison. This can take longer than a pooled search. A missing document, insufficient context or inconsistent evidence can cause the answer to be withheld. Related excerpts may still appear. Matching passages, general questions and larger selections keep the usual search behavior.

The table uses rules for field labels, common English predicates, numbers, dates and opposing terms. It can miss paraphrases, complex tables, OCR errors and conditions expressed elsewhere. Different dates, jurisdictions, groups or exceptions can explain seemingly incompatible values. Check the original wording and determine which policy applies. DocGems does not assign legal authority or choose a winning version. No flagged rows is not proof of agreement. For narrative documents use the existing Document tools comparison or a cited question.

The table scans up to 250,000 characters per document. It skips lines longer than 600 characters, retains up to 1,500 field labels and three distinct references per field per file, and displays up to 60 rows with potential conflicts first. Partial results are marked. A topic filter narrows extracted rows by literal text.

## API and verification

Use the existing authenticated `POST /v1/documents/analyze` endpoint with the active workspace headers. Supply `task` as `matrix` or `conflicts`, two to six distinct filenames in `files`, and optionally `topic`. For `changes` provide one filename and a retained `version` ID from its listing. The response includes ordered `columns`, `rows`, `partial` and `elapsed_ms`. Each row has a topic, status and a list of source cells aligned with the columns. Empty cells have no extracted reference. The existing `compare` task remains available for generated comparisons.

Run `python -m scripts.compare_documents` to check a synthetic six-file retrieval fixture and twelve labeled fields. The local run covered six files versus one in pooled retrieval, verified all 24 quoted field values, and flagged all six labeled conflicts with zero additional flags. Median table construction took 0.136 ms over 30 passes, excluding reading documents, retrieval and model generation. This small deterministic fixture does not measure production accuracy. The quality workflow saves `document-comparison.json`. No database migration, new model, reindex or environment setting is required for existing indexed files.
