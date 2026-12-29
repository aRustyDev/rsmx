---
name: resumx-architecture
description: Reason about rsmx's evidence model when organizing career facts, deciding what a job match supports, or interpreting differences between saved and fresh reports.
---

# rsmx Architecture

Start with the job criterion and ask what confirmed fact would establish it. rsmx keeps the original source, the reviewed facts, the embedding index, and the saved assessment as separate records. Use those distinctions to decide what to review or change.

## Understand the records

- A source document holds the original job text, résumé, or career notes. Source excerpts connect extracted facts to the text a human can review. Use them to resolve discrepancies and keep unknown details open.
- A job posting is a stable identity with versions. The selected version supplies the criteria and their priority, which can be required, preferred, or unspecified. Evaluate each criterion in the context of that version.
- Positions provide role and organization context. Experience items express individual activities, achievements, or projects. Credentials track qualifications with their issuer, status, and dates where known. Keep achievements specific enough to review and reuse. Record confirmed facts even when they are only relevant to one posting.
- The live job match evaluates confirmed experience and credentials. A résumé can supply source material for career intake. The fictional résumé comparison demonstrates a separate ranking workflow.

## Interpret a match

- The local embedding index uses a pinned model profile to represent criteria as queries and experience as documents. Lower cosine distance indicates closer semantic similarity. Use the ranking to find passages worth reviewing and the report's evidence to explain what is established.
- The current scorer marks a general criterion `supported` when a confirmed experience statement matches after case and whitespace normalization. A credential requires a matching confirmed, earned qualification that meets the criterion's configured kind, key, issuer if specified, and date checks. A tenure criterion needs review and receives `unknown`. For other criteria, `unknown` indicates that available facts need review or do not establish the criterion, while `no_evidence` means there were no confirmed records of the relevant evidence type.
- For example, “Built weekly SQL dashboards” may rank close to “At least three years of SQL reporting.” Review the dates and scope with the user. The similarity alone establishes neither duration nor continuity. Ask for the missing fact and update the career record when the user can substantiate it.
- Pending or failed embedding work can delay the whole match. Wait for indexing or resolve the worker error before interpreting coverage. Keep this operational state separate from criterion outcomes.

## Compare assessments over time

A completed report captures the job version, evaluation date, eligible facts and vectors, and results. Reopening the saved report shows what that run found. After changing a posting or confirming new career evidence, run a fresh match for an updated assessment.

For relationships and data ownership, consult the [schema overview](../../../docs/diagrams/rsmx-er.html). For the current decision rules, consult the [live matcher](../../../app/resumx/matching.py).
