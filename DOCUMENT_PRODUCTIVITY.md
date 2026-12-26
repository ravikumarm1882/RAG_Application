# Document productivity · v1.20.0–v1.20.5

## Start in Documents

Choose **Analyze** on one indexed document or select up to six documents in the current workspace and expand **Document intelligence**. Choose a local tool, optionally enter a focus phrase, then select **Run tool**. Expand **Found in** to check a quote and its location. For a PDF or slide with a page reference, use the preview. Results are temporary. Changing the selection or tool clears them.

No additional accounts, email service, API keys, Microsoft Office installation, SQL migration or environment settings are required for these tools. They process data on the DocGems server. Existing sign-in, vector storage, OCR and embedding settings still apply. Index files first for text tools. The existing model-generated Summarize and visual interpretation options keep their original model requirements.

## Choose a tool

| Milestone | Tool | How to use the result |
| --- | --- | --- |
| v1.20.0 | Executive or detailed summary | Two or up to eight representative excerpts per document. Detailed mode also looks for actions and constraints. Use a focus phrase such as renewal to narrow the selection. |
| v1.20.1 | Structured fields | Extract labeled values such as Policy number, Owner and Due date. The original sentence is evidence. Use JSON for field and value properties. |
| v1.20.1 | Timeline | Merge dated sentences across files and sort by normalized date. Numeric dates must have the year first, such as 2027-04-05. English month names work in either order, including 5 Apr 2027 and April 5, 2027. Ambiguous numeric, relative and invalid dates are skipped. |
| v1.20.2 | Classify, tag and find duplicates | Review a rule-based category and up to five keywords. Select multiple files to compare three-word sequences. A Jaccard similarity of 65% or above flags possible overlap. Check the sources before taking any action. No document is automatically deleted. |
| v1.20.3 | Analyze tables and chart series | Inspect numeric columns, trends and the source rows behind each series. |
| v1.20.4 | Download PDF, Word or Excel | Save a local result, including source locations. JSON remains available. |
| v1.20.5 | Citation-backed report | Combine per-document key points, actions, constraints and fields with a chronological event list. Each finding carries the original excerpt, filename and a page or line reference. |

Summaries and reports select original text without paraphrasing or generating unsupported conclusions. They are not translations. Topic matching uses a case-insensitive literal phrase. English rules identify fields, categories, actions and constraints. Repeated sentences are counted once per document. The scan covers up to 180,000 excerpt characters and 3,000 matching sentences per file. An excerpt is limited to 600 characters. Structured fields return up to 40 per file, or five in reports. Timelines show up to 150 events, or 25 in reports. Check the partial-results warning and verify the original documents before relying on a report.

Automatic library labels use the first 6,000 indexed characters and may differ from the longer classification scan. Categories include Finance, Policy, Agreement, Research, People, Project and General. Save your own labels to override them. Existing exact-content rejection during upload remains in effect. Shared templates can inflate overlap scores, and rewording can lower them.

## Tables and charts

Use CSV, Excel, Word, PowerPoint tables or chart series, or a ruled PDF table. The first row supplies column names. Numeric values support signs, decimal points, comma thousands separators, percentages and common currency symbols. Each unit is analyzed separately. At least two numeric observations are required. The chart uses row order and skips missing and nonnumeric cells. Expand **Show source rows** to see the row numbers and values. Check for date columns, identifiers, subtotals and mixed units before interpreting the results.

Review the count, skipped rows, minimum, maximum, mean, median, sum, first-to-last change and largest adjacent step. Relative change is shown only for positive starting values outside percentage series. A change between two percentages is in percentage points. The display is limited to 24 series, with the existing extraction limits of 30 tables, 500 rows per table and 100,000 cell characters. For screenshots or scanned charts use **Interpret an image or chart** with the existing local vision model and verify estimates manually.

## Export and privacy

Use a download button for local tools or extracted tables. DocGems reruns the selection against the current workspace when downloading. If an indexed text file has changed, reindex and rerun before exporting. The print option uses the displayed results. Use **Print / Save PDF** for text outside the direct PDF font's Western character set. Word and Excel preserve Unicode. Excel writes evidence as literal text to avoid executing spreadsheet formulas. Use JSON for typed data, full citation metadata and table structure. Export limits are 2,000 rows, 600,000 characters and 16,000 characters per cell. Downloaded files are ordinary unencrypted copies. Protect them according to the sensitivity of the originals.

No additional generation quota is consumed for these local tools. Existing authenticated workspace access, request limits, and write restrictions still apply. The API uses POST /v1/documents/analyze with files and task. Local task names are brief, detailed, records, timeline, classify, insights, tables and report. Add topic to filter text results. Set export_format to pdf, docx or xlsx to request an attachment.

## Upgrade and verification

Refresh the API extra with the project's normal installation process or rebuild the container. ReportLab is the new PDF dependency. Existing python-docx and openpyxl handle Word and Excel. Restart DocGems. An existing current index can be reused.

Run the library tests, Docker account isolation tests and python -m scripts.check_productivity_ui. The browser fixture exercises real local API data, file downloads and chart rendering in Chromium at desktop and mobile widths using synthetic documents and embeddings.
