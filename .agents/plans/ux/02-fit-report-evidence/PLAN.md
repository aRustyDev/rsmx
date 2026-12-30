# Distinguish confirmed evidence from suggested experience

**Priority** High

## Problem

The fit report appends confirmed evidence and suggested experience to the same unlabeled list. Readers can mistake a suggestion for support for the criterion.

## Implementation

- Inside each expanded criterion, render separate **Confirmed evidence** and **Suggested experience** groups. Use descriptive headings and native lists so readers can navigate the groups.
- Render confirmed excerpts from the evidence array with the existing excerpt field fallback. If the array contains no displayable excerpt, show **No confirmed evidence**.
- Render suggested experience from the candidates array using the existing text fallback. Show the group when at least one candidate has displayable text. Preserve the response order within each group.
- Render source excerpts as plain text and keep the existing explanation above the two groups.

## Acceptance checks

- Open four fictional criteria covering confirmed evidence only, suggestions only, both, and neither. Verify that each excerpt appears in the correct group and that a suggestion alone leaves **No confirmed evidence** visible.
- Verify that missing arrays and blank excerpts produce readable empty states rather than empty bullets.
- Expand a criterion at 320 px and 900 px in both themes and check that the headings and lists remain readable with long excerpts.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Fit report renderer](../../../../public/js/job_match_report.js)
- [Fit report styles](../../../../public/css/job_match_report.css)
- [Saved report data](../../../../app/resumx/matching.py)
