# Make saved rows identifiable and selection visible

**Priority** Medium

## Problem

Jobs with the same title appear identical in the record list. The active record's background and border are its only visual selection cues.

## Implementation

- Show the existing organization as secondary text beneath each job title when it is present. Let both lines wrap and retain the native row button.
- Show **Selected** on the active record and keep its existing programmatic current state. Use a placement that remains legible with long titles and works in forced colors.
- Use logical start alignment for record rows so text follows the reading direction.

## Acceptance checks

- Open a list containing two jobs with the same title and different organizations plus a job with no organization. Verify that the first two are distinguishable and the third has no blank metadata row.
- Select a record and inspect the list in forced colors or grayscale. Verify the visible marker and programmatic current state.
- At 320 px and 900 px in both themes, check long titles and organization names in LTR and RTL. Verify that the record remains a single reachable keyboard control.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Editor record rows](../../../../public/js/editor.js)
- [Record row styles](../../../../public/css/editor.css)
- [Existing organization data](../../../../app/resumx/editor.py)
