# Explain fit report loading and failure states

**Priority** High

## Problem

The fit report displays serialized JSON when indexing is pending. Its generic failure message gives no recovery step, and the status element has no live announcement.

## Implementation

- Make the fit report's message container a persistent polite live region. Keep the existing waiting message until the host delivers a result.
- For `indexing_pending`, render the structured message as plain text and show the pending criterion, pending experience, and failed counts when supplied. Use the existing failed-embedding recovery message from the backend when available.
- For an error or incomplete result, display a readable message directing the user to retry the match or reopen the saved report from chat. Present one status update per result and show the report on completion.

## Acceptance checks

- Deliver pending indexing, failed embeddings, and a generic error through simulated MCP messages. Verify that messages and counts are human-readable and each error includes a recovery step.
- Deliver a completed report after a pending state. Verify that the previous message clears and the report becomes visible. Check the live-region semantics with the browser accessibility tree and verify the spoken update with a screen reader when available.
- Check that long status messages wrap at 320 px and 900 px in both themes.
- From the workspace root, run `uv run --locked python -m unittest discover -s tests -v`.

## Relevant files

- [Fit report markup](../../../../public/html/job_match_report.html)
- [Fit report renderer](../../../../public/js/job_match_report.js)
- [Indexing status payload](../../../../app/resumx/matching.py)
