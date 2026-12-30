# Align experience report distances on narrow panels

**Priority** Low

## Problem

At narrow widths, the distance moves to a line beneath its experience entry and uses the leading edge. A shared trailing edge makes exact distances easier to scan.

## Implementation

- Keep the one-column layout at 360 px and below. Align the distance element to the logical trailing edge so each row's value ends at the same edge in either reading direction.
- Preserve the wide layout's distance column, tabular numerals, six-decimal precision, and DOM order.

## Acceptance checks

- At 320 px and 360 px, render three fictional experience entries with different text lengths. Verify that wrapping leaves all three values aligned on the trailing edge in LTR and RTL.
- At 900 px, confirm that the distance column still aligns and every value retains six decimal places. Check both themes.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Experience report styles](../../../../public/css/experience_report.css)
- [Experience report markup](../../../../public/html/experience_report.html)
