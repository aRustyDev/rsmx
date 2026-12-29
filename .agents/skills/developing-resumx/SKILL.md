---
name: developing-resumx
description: Extend or fix rsmx source code, including the Python CLI and services, MCP tool contracts, editor and report views, SQLite migrations, indexing, and matching.
---

# Developing rsmx

Read the [workspace instructions](../../../AGENTS.md) and the nearest applicable `AGENTS.md` before editing. Trace the requested behavior from its real entry point through the owning service and existing tests.

## Find the right layer

- Keep Python source under `app/resumx/`. The [application map](../../../app/README.md) locates the CLI, MCP server, intake, editor, worker, matcher, and replay code. Use `resumx.paths` for shared workspace paths. Preserve `python -m resumx`, `python -m resumx.mcp_app`, and the existing fallback to `data/resumx.sqlite3` when `data/sqlite.db` is absent.
- For MCP changes, inspect the [server](../../../app/resumx/mcp_app.py) and the input schema in the owning service. Keep tool registration, dispatch, input schema, read/write annotations, resource metadata, structured result, and text fallback consistent. Check callers in chat and in the editor or report, including hosts that present only text.
- For views, follow the [asset guide](../../../public/README.md). Keep each view's HTML, CSS, and JavaScript in their corresponding `public/` directories and shared branding and host theming in the theme files. Preserve the template's local asset references so the server can inline the resource. Restart the MCP server to inspect changed assets in a host.
- For schema changes, use the [base schema and numbered migrations](../../../data/schema/schema.sql) with the [migration registry](../../../app/resumx/migrate.py). Test fresh installation and upgrades from supported existing databases. Use a temporary database or a backup copy for testing and the documented diagram generator when updating schema diagrams.

## Preserve the behavior callers rely on

- Intake previews report validation issues and keep drafts in memory. Saves require confirmation of a valid draft. Preserve exact source spans, transaction boundaries, workspace ownership, and receipt-based retries. Existing job edits create a new version, and editor updates check the loaded revision before writing.
- Saves and indexing have separate outcomes. Preserve queue ownership, profile and role compatibility, and checks that discard results for changed text. Worker failures should leave retryable work and let callers distinguish a committed save from an indexing error.
- Match runs read the selected job version and the same owner's confirmed career records in one consistent read. A completed run captures eligible facts and vectors before ranking limits are applied and stores the outcome with the profile, as-of date, and scorer revision. Keep saved reports readable after later edits. When scorer behavior changes, use a new revision and retain the original implementation where replay needs it.

## Verify through the entry point

Run the required suite from the workspace root:

```sh
uv run --locked python -m unittest discover -s tests -v
```

Use the existing [MCP flow test](../../../tests/test_real_mcp_flow.py) as a pattern for checking preview, save, index, match, and reopen through an in-memory MCP client and a temporary SQLite database. Use fixture vectors or mock Ollama for deterministic tests. For a tool or view change, verify the tool listing, resource read, and result shape together. If a flow uses the editor, exercise its normal tool calls and important error states. Use fictional content for any manual embedding or widget check.
