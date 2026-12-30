# Install rsmx from GitHub in Claude Code and Codex

## Outcome

Install rsmx from one GitHub repository in both apps. Both installs expose every rsmx skill and launch the local MCP server against one durable workspace. A user sets up that workspace from either host, then uses the same records and saved reports from the other.

## Repository layout

Use the repository root as the plugin root so existing skill links to the README, schema, and application source resolve in installed copies. Both plugin manifests point to `./.agents/skills/`.

```text
rsmx/
├── .agents/
│   ├── plugins/marketplace.json
│   └── skills/
│       ├── rsmx/SKILL.md
│       ├── using-resumx-mcp-app/SKILL.md
│       ├── resumx-architecture/SKILL.md
│       └── developing-resumx/SKILL.md
├── .claude-plugin/
│   ├── marketplace.json
│   └── plugin.json
├── .codex-plugin/plugin.json
├── packaging/
│   ├── claude-mcp.json
│   └── codex-mcp.json
├── app/resumx/                        # Application, setup, and launcher code
├── public/                            # MCP App views
├── data/schema/                       # Schema and migrations
└── pyproject.toml and uv.lock
```

The new `rsmx` skill handles setup and routes requests to the existing workflows. `using-resumx-mcp-app` retains intake, confirmation, and report instructions. `resumx-architecture` retains evidence and report interpretation. `developing-resumx` guides changes in an editable source checkout. Add `rsmx` to the repository skill index. [Claude plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference) · [Codex plugin packaging](https://developers.openai.com/plugins/build/plugins)

## Implementation

### 1. Prove packaging and discovery

- Add an `rsmx` entry to each marketplace, pointing to the same plugin root. Set the same release version in both manifests. Test both install paths from a clean, pinned Git ref.
- Configure both host manifests to load all four skills and start the same local stdio launcher. Claude resolves `${CLAUDE_PLUGIN_ROOT}` in the launch arguments. Codex resolves a relative `cwd` of `.` to the installed plugin root. Verify the setup skill loads before MCP is configured. [Codex plugin working-directory resolution](https://github.com/openai/codex/blob/main/codex-rs/codex-mcp/src/plugin_config.rs)
- Test discovery from outside the rsmx checkout so repo-local skills cannot mask a broken plugin install. Check `/rsmx` and its qualified form `/rsmx:rsmx` in Claude Code, and select `rsmx` from the `$` picker and `/` menu in Codex. Check that all three existing skills appear too.
- Test startup from the desktop apps on macOS and Windows, including paths with spaces. Use host-visible `uv` for the bundled launch command. If a host cannot find it, offer a generated MCP configuration with the absolute `uv` path from setup. Switch to that registration in the affected host so it has one active rsmx server. [Claude MCP launcher variables](https://code.claude.com/docs/en/plugins/manifest-reference#where-each-variable-resolves) · [Codex local stdio setup](https://developers.openai.com/plugins/deploy/desktop-only#configure-a-local-mcp-server)

### 2. Provision one user workspace

- Add `python -m rsmx setup` as the common setup entry point. Make `/rsmx setup` and `$rsmx setup` start it through the host's local command capability. Check for `uv` and Ollama first, and give the README's OS-specific instructions when either is missing. Setup must be reachable independently of the rsmx MCP server.
- Let the user select an existing rsmx workspace or provision a durable checkout from the pinned release, for example `~/rsmx`. Run `uv sync --locked --managed-python`, pull the configured embedding model if needed, and run the existing `python -m rsmx init` in that workspace. Preserve existing data and use the documented backup and migration flow for upgrades.
- Store the canonical workspace path, database path, and absolute `uv` path in one user-owned binding, proposed as `~/.rsmx/workspace.json`. Write the binding atomically after successful initialization and serialize setup attempts from the two hosts. A repeat invocation reuses the selected workspace and checks its readiness. If setup stopped partway, rerun it against the same checkout. A workspace switch requires an explicit selection.
- Add a local status check that reports the selected workspace, resolved database, and missing prerequisites without changing files. [Existing setup](../../README.md#2-install-the-prerequisites) · [Database path resolver](../../app/resumx/paths.py)

### 3. Launch both hosts against the same database

- Have both launchers read the shared binding and start the equivalent of `uv --directory <workspace> run --offline --no-sync python -m rsmx.mcp_app`. Run from the selected workspace so both hosts use the same Python dependencies, application code, and schema. Pass paths as separate arguments and keep setup messages off the server's stdout.
- Preserve the current database resolution order. New workspaces use `data/sqlite.db`. An existing `data/resumx.sqlite3` remains active when `sqlite.db` is absent. If the binding is missing, the saved database is missing, or the resolver now selects a different file, stop with an actionable setup diagnostic before starting MCP.
- Start one local stdio process per host. Reuse SQLite write transactions, editor revision checks, and embedding queue claims to coordinate concurrent use. The durable workspace sits outside both plugin caches and survives plugin updates and removal. Use the common workspace to upgrade the runtime once.
- Preserve the existing `rsmx` and `resumx` module entry points and manual MCP setup. Keep preview and confirmation in the host that started the intake. Drafts live in that MCP process and committed records are shared. [MCP entry point](../../app/resumx/mcp_app.py) · [SQLite initialization](../../app/resumx/migrate.py) · [Embedding worker](../../app/resumx/worker.py)

### 4. Document first-run installation

| Host | Install from GitHub | Run setup |
| --- | --- | --- |
| Claude Code, including Claude Desktop's Code tab | `/plugin install rsmx --marketplace OWNER/rsmx` | In a local session, run `/rsmx setup`, then reload the plugin or reopen the session as needed. |
| Codex in ChatGPT Desktop | `codex plugin marketplace add OWNER/rsmx`, then install **rsmx** from Plugins | In a **This computer** chat, select `$rsmx` and send `setup`, then reopen the chat as needed. |

Document both paths in the README. The second host should recognize the completed setup and report the same workspace and database before it opens the editor. Document recovery for a missing executable, a stopped Ollama service, and a moved workspace. The commands above describe the intended install once the manifests are published. [Claude GitHub installation](https://code.claude.com/docs/en/plugins/install#add-a-marketplace-and-install-in-one-command) · [Codex marketplace setup](https://developers.openai.com/plugins/build/plugins#add-a-marketplace-from-the-cli)

## Verification

### Automated checks

1. Validate both catalogs, both plugin manifests, both MCP launch definitions, and every skill and its repository links from a clean release package. Verify the package includes the app, schema, and views and excludes SQLite files, sidecars, backups, and `.venv`.
2. In temporary directories, test fresh setup, repeat setup, interrupted setup, an existing `resumx.sqlite3`, a path with spaces, and a moved workspace. Verify the binding stays on the intended file and a missing binding cannot create a database in either plugin cache.
3. Start two independent stdio MCP processes from different working directories using one temporary workspace binding. Confirm a uniquely named fictional job in one process and fetch its exact version ID and source text in the other. Stage fixture vectors, save a match in the second process, and reopen it by run ID in the first. Compare the saved report results. [Existing MCP integration flow](../../tests/test_real_mcp_flow.py)
4. Load the same job revision in both processes, save from the first, then submit the stale revision from the second. Verify the stale submission is rejected and a refresh returns the committed version. Exercise concurrent starts against a fresh temporary database.
5. Run `uv run --locked python -m unittest discover -s tests -v` from the repository root.

### Desktop acceptance

Use separate plugin installs, an isolated test workspace, and fictional material. Run the flow on macOS and Windows before claiming support for both.

1. Install in Claude Code first, run setup, and record the canonical database path from the local status check. Install in Codex, verify all four skills, and verify that it reports the same path without provisioning another workspace. Repeat with Codex first in a separate temporary workspace.
2. Preview and confirm a uniquely named job and supporting career evidence in Claude Code. Read back the exact saved job version and evidence in Codex. After indexing completes, run a match in Codex and capture its `match_run_id`. Reopen that exact run in Claude Code and compare the job version, criterion statuses, and evidence. Use the fictional demo separately to check the connection, since the demo uses its own temporary database.
3. Open the bound SQLite file read-only and verify it contains the marker job and the same match run. Verify that the plugin caches contain no newly created rsmx database. Record the app and plugin versions, the canonical test database path, and the IDs from each host.
4. Reinstall one plugin and restart both apps. Reopen the same run in both without rerunning setup or the match. Verify the editor and report views where the host renders MCP Apps, and use the structured or text results to verify the workflow on hosts that present it as text.
