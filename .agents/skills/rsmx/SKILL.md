---
name: rsmx
description: Set up the shared rsmx workspace, open its editor, or choose a job intake, career intake, or match report workflow.
---

# rsmx

## Set up or check the workspace

For a setup request, use the local shell. The repository or plugin root is three directories above this file and contains `pyproject.toml`.

1. Check that `uv` is available. If it is missing, use the [workspace prerequisites](../../../README.md#2-install-the-prerequisites) for the user's operating system.
2. Run `uv --directory <absolute-plugin-root> run --no-project --python 3.12 python -m rsmx setup --status`. The status check works before the MCP server connects.
3. Reuse the configured workspace. For a first install, use an existing rsmx workspace identified by the user, or use the default in their home directory. Pass a user-selected path with `--workspace <absolute-workspace>`. Run the same command with `setup` and any workspace argument in place of `setup --status`.
4. Report the workspace and database paths. If the host tried to connect before setup finished, reload or restart the MCP connection. Use the README's plugin setup troubleshooting if the host cannot locate `uv`.

## Use rsmx

- To open the editor, call the connected rsmx tool `open_resumx_editor`.
- For a fictional demo, intake, matching, or a saved report, follow [Using rsmx MCP App](../using-resumx-mcp-app/SKILL.md).
- For evidence and match interpretation, follow [rsmx Architecture](../resumx-architecture/SKILL.md).
- For changes to the application, follow [Developing rsmx](../developing-resumx/SKILL.md) from an editable source checkout.

If invoked without a task, show whether a shared workspace is configured and offer to open the editor or set up the workspace. Changes to career and job records follow the existing editor save and intake confirmation workflows.
