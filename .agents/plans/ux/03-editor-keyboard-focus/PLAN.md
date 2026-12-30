# Restore editor keyboard focus after rerenders

**Priority** High

## Problem

The editor replaces focused controls when the user switches sections, opens records, or adds criteria. Chromium then reports the document body as focused.

## Implementation

- After a section change, retain focus on the active section button across the rerender. Preserve the existing navigation buttons and their pressed state.
- After opening or creating an editable record, move focus to its first enabled editable control. Make the form heading programmatically focusable for the fallback. Preserve the existing focus targets for the import form and résumé export.
- After adding a criterion, focus its first editable control. After removal, focus the next criterion at the removed row's index, the previous criterion if the removed row was last, or **Add criterion** if no criteria remain.
- Apply focus only after the matching user-initiated action renders its result. Keep the existing discard guard and leave the initiating control focused when the user cancels.

## Acceptance checks

- Use only the keyboard to switch sections, open and add records, and add and remove criteria. Verify the specified focus target and a visible ring after every action, including removal of the sole criterion.
- Verify the existing focus behavior for opening an import and choosing a résumé export format.
- At 320 px and 900 px in both themes, check that focus stays visible. Cancel a discard prompt during keyboard navigation and confirm that focus and draft values remain in place.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Editor renderer and event handlers](../../../../public/js/editor.js)
- [Shared focus styles](../../../../public/css/theme.css)
