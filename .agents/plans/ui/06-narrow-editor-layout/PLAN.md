# Keep the record and Save reachable in narrow panels

**Priority** Medium

## Problem

At 320 px, a short record scroller sits above the editor. In the eight-criterion fixture, the form starts 441 px down and **Save changes** is roughly 6,300 px down.

## Implementation

- Keep the current two-pane layout above 580 px. At 580 px and below, show the record list until the user opens or creates a record, then show its detail. Reuse the active section, selection, and draft state when the viewport changes.
- Add a Back button in the detail with a section-specific label such as **Back to jobs**. Use the existing unsaved-change guard. Return focus to the row or action that opened the detail, with the list heading as a fallback. On opening the detail, focus the first editable field or use the existing import or export focus target.
- Place Save beneath the scrollable form body in the same native form so it stays visible during editing. Bound the body height relative to the panel with a fixed maximum so host auto-sizing cannot expand the scroller to the entire form. Let short forms use their natural height.
- Keep criterion text, type, priority, and required source excerpts visible. Place optional criterion fields in a native disclosure. Reveal the disclosure before native validation focuses any invalid field inside it and keep enough scroll room above Save for the last field and its feedback.

## Acceptance checks

- At 320 px, open a fictional job with eight criteria, reach the final field, and submit without leaving the editing view. Check that Save stays visible and that a focused field and its error can scroll fully above it.
- Verify the Back action, focus return, and discard confirmation using only the keyboard. Resize across 580 px with an unsaved draft and verify that the draft and selected record survive.
- Check both themes at 320 px and 900 px. Verify that narrow import, new-record, and export details can all return to their lists. Exercise the form in a host that honors size-change notifications when available.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Editor layout](../../../../public/css/editor.css)
- [Editor markup](../../../../public/html/editor.html)
- [Editor render, save, and host sizing](../../../../public/js/editor.js)
