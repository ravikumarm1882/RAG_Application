# Answer quality and evidence verification

## Reading an answer

Choose **Answer with citations** and open the numbered references beside a finding. A **Direct quote** matches the wording of a cited excerpt after case, outer whitespace and trailing periods are normalized. A **Reworded claim** uses different wording. Check the quoted source for dates, amounts, exceptions and who the rule applies to. The labels describe text matching. They do not estimate the probability that the answer is correct.

In Quick and Balanced modes an answer may contain only the claims that passed verification. A notice tells you when other claims were omitted. Deep Research withholds the entire answer if any proposed claim is rejected. A comparison still requires support from every selected document.

## When an answer is withheld

| Message topic | What to check |
| --- | --- |
| No passages or incomplete question coverage | Check the workspace, file selection and search method. Try a distinctive term from the document. |
| Missing, unsupported or clipped citation | Choose **Matching passages** and press **Send**. Check the full sentence and nearby conditions. |
| Value, date or subject mismatch | Confirm which product or group the amount describes and check the units. |
| Changed rule or missing condition | Look for eligibility, exceptions and words such as *not* or *only if*. |
| Conflicting figures or opposing rules | Open **Compare documents** to check effective dates and scope. DocGems does not choose an authoritative version. |
| Incomplete comparison or evidence chain | Check whether each selected document has indexed text and whether the cited links support all steps. |
| Context or local capacity limit | Narrow the question or selection. For memory pressure, free resources or ask the administrator about a smaller model. |

Related excerpts are supplied for review when available. An empty search, a model declining to propose claims and rejected citations can now produce different explanations. Earlier saved conversations may have only the generic message. No rejected model text is added to the explanation.

## Implementation and limitations

The automatic strategy checks that references resolve to retrieved passages and quotes occur intact. Additional checks cover common numeric units, numeric date strings, competing values in distinct clauses, opposed English policy terms with matching context and selected qualifying phrases. Ambiguous direct lookups can abstain. Exact quotations from different files may disagree in a comparison. Conflicts within a file can still block it.

For one-word questions, a single adjacent transposition can match a limited vocabulary of document terms after retrieval. This does not rewrite stored queries or guarantee keyword retrieval. Choose Hybrid if a misspelling returns no passages.

These rules cannot prove entailment. They may miss indirect contradictions, complex tables, changes in actor, different date formats or paraphrases, especially in other languages. They can reject a valid paraphrase. Check the source before acting on an answer.

## API and CLI

Private AI using the automatic strategy may add an optional `review` object to an answer, including the response inside a chat turn and JSON CLI output. Existing `status`, `claims`, `passages` and `evidence_confidence` fields keep their meanings. A withheld answer may carry `review.reason` such as `conflicting_rules`, `quantity_mismatch` or `question_coverage`. A partial result may carry `review.omitted`, the number of proposed claims removed. Treat unknown or missing reasons as a generic verification failure. Saved turns retain the decision and text exports include the explanation. The review is scoped to one request.

## Checking the decision thresholds

Run `python -m scripts.check_verification` from the project root. The quality workflow includes `verification.json` in its artifact. Each case supplies retrieved text and a proposed citation so retrieval and model variability do not obscure verification errors. CI fails on either a supported answer being withheld or an unsupported answer being accepted.

| Labeled cases | v1.19.3 | v1.19.4 |
| --- | ---: | ---: |
| Supported answers withheld, out of 10 | 1 | 0 |
| Unsupported answers accepted, out of 12 | 5 | 0 |

These 22 synthetic cases guided development. They are a regression check, not an independent estimate of production accuracy. Use the separate automatic quality suite for end-to-end coverage. No migration, model download, reindex or environment change is required for this feature.
