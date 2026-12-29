# Application

The `resumx` package contains the local CLI, MCP server, SQLite migrations and queries, job and career intake, editor, matching, and embedding worker. Run the CLI with `python -m rsmx` and the MCP server with `python -m rsmx.mcp_app`. Existing workspaces can continue to use `python -m resumx` and `python -m resumx.mcp_app`.

- [MCP server and tool registry](resumx/mcp_app.py)
- [Job and career intake](resumx/intake.py)
- [Editor reads and writes](resumx/editor.py)
- [Matching](resumx/matching.py) and [replay](resumx/match_replay.py)
- [CLI](resumx/__main__.py) and [embedding worker](resumx/worker.py)
