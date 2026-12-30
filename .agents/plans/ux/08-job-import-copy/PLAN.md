# Describe the next step in each job import path

**Priority** Medium

## Problem

**Continue to review** suggests that fields have already been extracted. Paste and file imports open a manual form with a blank title and criterion.

## Implementation

- For paste and file, use **Add job details** on the source submit button and resulting form heading. In the manual form, tell users to add the title and at least one criterion before saving. Preserve the original text from the selected source.
- For URLs, keep **Ask assistant to import** at the request step and use **Review imported job** for the review returned by the assistant. Track whether the existing review stage came from manual preparation or the assistant so the heading and guidance match.
- Keep the existing source picker, URL fallback, validation, and save behavior.

## Acceptance checks

- Paste a fictional posting and load the same text from a UTF-8 local file. Verify the source button, manual form heading, original text, empty fields, and save guidance in each case.
- Simulate an assistant result with populated fields and verify **Review imported job**. Simulate a declined host message and verify that the copy-to-chat fallback still offers a reachable recovery path.
- At 320 px and 900 px in both themes, verify that the action and heading wrap without clipping and the next action is clear.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Import form template](../../../../public/html/editor.html)
- [Import source switch and review rendering](../../../../public/js/editor.js)
