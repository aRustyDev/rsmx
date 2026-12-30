# Put save errors where users can recover

**Priority** High

## Problem

Rejected saves report errors above the editor. A user submitting a long form can stay near Save while the error is off screen and keyboard focus has moved to the document body.

## Implementation

- Keep preview issues separate long enough to identify fields using the existing issue prefixes and field references. Use stable field identifiers for the entry and its criteria. Associate source quote and offset errors with the corresponding criterion input, and associate identifiable date and content errors with their inputs. Use a form-level error for ambiguous messages.
- Show each field error next to the input. Set `aria-invalid` and append the error element to `aria-describedby`. Open any enclosing disclosure, focus the first identified invalid field in form order, and clear its error when the value changes.
- Place errors without a reliable field mapping in a focusable message beside Save. Keep form values, dirty state, and the current record after a failed request. For a stale revision, tell the user to copy their edits before selecting **Refresh** to load the latest record, and retain the existing discard confirmation.
- Distinguish a rejected save from a committed save followed by a refresh failure. Keep the existing preview, confirmation, save, and refresh calls and their ordering.

## Acceptance checks

- Submit a new posting whose criterion excerpt is absent from the source. Verify that the error appears beside the correct excerpt and focus lands on its field. Repeat with an identifiable invalid date.
- Simulate a stale revision and a request timeout. Verify that the message beside Save gets focus, includes a recovery step, and leaves the entered data in place.
- Simulate a successful save followed by a failed refresh. Verify that the message confirms the save and gives a refresh step. Check feedback visibility in a long form at 320 px and 900 px in both themes.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Editor save flow](../../../../public/js/editor.js)
- [Intake validation messages](../../../../app/resumx/intake.py)
- [Saved record validation and revision checks](../../../../app/resumx/editor.py)
