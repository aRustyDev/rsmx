# Show outcomes in collapsed fit report rows

**Priority** High

## Problem

Collapsed criteria show only the criterion text. In a report with eight criteria, the reader has to open all eight to see their outcomes. Saved report data already includes the outcome and priority.

## Implementation

- Use the existing fit report renderer for both a fresh match and a reopened report. Put the criterion text, outcome, and priority in each native disclosure summary. Keep the explanation and excerpts in the expanded content.
- Show a compact count for each outcome present above the list. Use the same outcome labels in the counts and rows and keep the criteria in posting order.
- Render the stored outcomes as **Supported**, **Partial**, **No evidence**, **Unknown**, and **Conflict**. Use **Unknown** for missing or unrecognized outcomes. Display **Required**, **Preferred**, or **Priority unspecified** using the row's priority value.
- Show **No criteria in this report** when the list is empty. Let long criterion text and metadata wrap at narrow widths and keep the disclosure cue visible.

## Acceptance checks

- Open a fictional eight-criterion report with all rows collapsed. Verify that all eight outcomes and priorities are visible and the counts match the rows.
- Exercise every stored outcome, a missing outcome, a missing priority, and an empty report. Verify that a reopened report shows the same outcomes as the corresponding fresh report.
- At 320 px and 900 px in both themes, tab to a row and expand it with the keyboard. Verify that long text wraps, focus stays visible, and there is no horizontal overflow.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Fit report renderer](../../../../public/js/job_match_report.js)
- [Fit report styles](../../../../public/css/job_match_report.css)
- [Saved report data](../../../../app/resumx/matching.py)
