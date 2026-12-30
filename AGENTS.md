# Working on rsmx

Use `app/resumx/` for Python source and `public/` for MCP view assets. The workspace commands are `python -m rsmx` and `python -m rsmx.mcp_app`. Preserve the `python -m resumx` and `python -m resumx.mcp_app` entry points used by existing workspaces.

Keep schema changes in `data/schema/`. Use temporary databases when testing changes. Run `uv run --locked python -m unittest discover -s tests -v` from the workspace root.

## rsmx skills

- [rsmx](.agents/skills/rsmx/SKILL.md) — Use to set up or check the shared plugin workspace and open the editor.
- [Using rsmx MCP App](.agents/skills/using-resumx-mcp-app/SKILL.md) — Use for demos, editing records, reviewing imports, and running or reopening match reports.
- [rsmx Architecture](.agents/skills/resumx-architecture/SKILL.md) — Use to organize career evidence, interpret what a match supports, or compare saved and fresh reports.
- [Developing rsmx](.agents/skills/developing-resumx/SKILL.md) — Use to change or test the Python app, MCP tools, views, matching, or SQLite schema.
