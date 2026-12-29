---
name: using-resumx-mcp-app
description: Operate the local rsmx MCP App when the user wants a fictional demo, the editor, job or career intake, a new match report, or a saved report.
---

# Using rsmx MCP App

Discover the connected rsmx tools first. The example server name is `rsmx`, but the workspace can use a different name. If the server is unavailable, follow the local MCP App setup in the [workspace README](../../../README.md#8-use-the-local-mcp-app). It starts `python -m rsmx.mcp_app` over STDIO from the rsmx workspace. Ollama and the configured local model are needed for embedding work.

## Open a view

- Call `show_fictional_match_report` for a fictional résumé comparison or `show_fictional_experience_report` for a criterion ranked against three fictional experience entries. The demos use temporary data and are the quickest way to check a connection.
- Call `open_resumx_editor` to open the Jobs, Positions, Experience, and Credentials tabs. Add or select an entry and use the editor's save action after reviewing the fields. A job edit creates a new posting version. An experience edit queues the changed text for indexing. If an entry changed after it was opened, refresh and reapply the intended edit to the current record.
- If the host renders a tool result as text, use its text or structured result to report the same findings. For an unavailable editor view, guide the user through the available chat tools. `get_editor_data` can look up saved records and IDs.

## Review and save source material

1. For jobs, call `preview_job_posting` with a `postings` list containing the original text, title, and extracted criteria for each posting. Keep required, preferred, and unspecified priority distinct. Include organization, source URL, and `replaces_job_version_id` when applicable. For browser import, read the page using the host's browser tool and, if available, call `review_imported_job_description` with a single `posting` containing the captured text, URL, title, and sourced criteria. This opens an unsaved review. If the page or import tool is unavailable, use text the user pastes or imports in the editor.
2. For career history, call `preview_career_history` with the original text and `source_kind` of `resume` or `notes`. Extract supported positions, experiences, and credentials. Link an experience to an existing `position_id` or a zero-based `position_index` within that draft. Leave unknown dates, metrics, and qualifications unspecified.
3. Supply a verbatim `source_quote` for every job criterion and career entry. Use the zero-based character offset `source_start` to disambiguate a repeated quote. Show the draft and any validation issues. Revise and preview again when the user corrects the extraction or the preview expires.
4. After the user confirms a valid chat draft, call the matching save tool, `save_job_posting` or `save_career_history`, with that `draft_id` and `confirmed: true`. Report what was saved, including the returned job version ID and any indexing status. If the save succeeded and indexing failed, keep the saved IDs and retry indexing from that state.

The SQLite database and embedding processing are local. Text pasted into chat and excerpts returned through MCP are visible to the assistant and its host. Use fictional data for a connection check.

## Run or reopen a match

- Call `run_job_match` with the saved `job_version_id`, using the version the user intends to evaluate. Supply `as_of_date` in `YYYY-MM-DD` when the user wants a particular evaluation date. A successful run saves a report and returns its `match_run_id`.
- On `indexing_pending`, report the pending work and retry after indexing finishes. If queue work failed, use the returned message and the README's Ollama and model checks before retrying. Indexing state is separate from the criterion results.
- Summarize the criterion statuses and their supporting evidence or suggested experience. A lower cosine distance ranks a suggestion closer in meaning. The criterion status expresses what the confirmed evidence supports.
- Call `get_match_report` with the `match_run_id` to reopen the saved result. Run the match again when the user wants a fresh evaluation.
