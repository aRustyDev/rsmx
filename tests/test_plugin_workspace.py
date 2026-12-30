from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import sys
import tempfile
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from resumx.__main__ import process_pending
from resumx.migrate import initialize
from resumx.paths import ROOT
from resumx.plugin_workspace import (
    Workspace, _provision, _require_workspace, configure_workspace, read_binding, write_binding,
)


class PluginWorkspaceTests(TestCase):
    def test_reuses_legacy_database_and_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "shared workspace"
            db = root / "data" / "resumx.sqlite3"
            initialize(db)
            (root / "rsmx").mkdir()
            (root / "rsmx" / "mcp_app.py").touch()
            (root / "pyproject.toml").touch()
            runner = (root / ".venv" / "Scripts" / "python.exe" if os.name == "nt"
                      else root / ".venv" / "bin" / "python")
            runner.parent.mkdir(parents=True)
            runner.touch()
            config = Path(directory) / "settings" / "workspace.json"
            with closing(sqlite3.connect(db)) as conn:
                models = dict(conn.execute("SELECT model_name, model_revision FROM embedding_profiles"))
            with patch("resumx.plugin_workspace.shutil.which", return_value=sys.executable), \
                 patch("resumx.plugin_workspace._run") as run:
                configure_workspace(config, root, lambda: models)
                first_commands = run.call_count
                workspace = configure_workspace(config, None, self.fail)
            self.assertEqual(first_commands, 2)
            self.assertEqual(run.call_count, first_commands)
            self.assertEqual(workspace.database, db.resolve())
            self.assertEqual(_require_workspace(config), workspace)
            self.assertFalse((db.parent / "sqlite.db").exists())
            db.rename(db.with_suffix(".moved"))
            with self.assertRaisesRegex(RuntimeError, "Expected rsmx database"):
                _require_workspace(config)
            self.assertFalse((db.parent / "sqlite.db").exists())

    def test_failed_setup_can_retry_without_creating_a_second_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "workspace"
            config = Path(directory) / "workspace.json"
            with patch("resumx.plugin_workspace.shutil.which", return_value=sys.executable), \
                 patch("resumx.plugin_workspace._run", side_effect=RuntimeError("dependency error")):
                with self.assertRaisesRegex(RuntimeError, "dependency error"):
                    configure_workspace(config, root, self.fail)
            self.assertIsNone(read_binding(config))
            self.assertTrue((root / "rsmx" / "mcp_app.py").is_file())
            self.assertEqual(list((root / "data").glob("*.sqlite3")), [])
            self.assertEqual(list((root / "data").glob("*.db")), [])

            def run(args, cwd):
                if args[-1] == "init":
                    initialize(cwd / "data" / "sqlite.db")

            def models():
                with closing(sqlite3.connect(root / "data" / "sqlite.db")) as conn:
                    return dict(conn.execute("SELECT model_name, model_revision FROM embedding_profiles"))

            with patch("resumx.plugin_workspace.shutil.which", return_value=sys.executable), \
                 patch("resumx.plugin_workspace._run", side_effect=run):
                workspace = configure_workspace(config, root, models)
            self.assertEqual(workspace.database, (root / "data" / "sqlite.db").resolve())
            self.assertEqual(read_binding(config), workspace)

    def test_manifests_include_the_same_skill_inventory(self):
        expected = {"rsmx", "using-resumx-mcp-app", "resumx-architecture", "developing-resumx"}
        for relative in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
            manifest = json.loads((ROOT / relative).read_text(encoding="utf-8"))
            skills = ROOT / manifest["skills"]
            names = {path.parent.name for path in skills.glob("*/SKILL.md")}
            self.assertTrue(expected <= names, names)
            self.assertTrue((ROOT / manifest["mcpServers"]).is_file())


class PluginStdioTests(IsolatedAsyncioTestCase):
    def _server(self, manifest, plugin_root, config, *, placeholder=None):
        entry = json.loads((ROOT / manifest).read_text(encoding="utf-8"))["mcpServers"]["rsmx"]
        args = entry["args"]
        if placeholder is not None:
            args = [arg.replace(placeholder, str(plugin_root)) for arg in args]
        return StdioServerParameters(
            command=entry["command"],
            args=args,
            cwd=plugin_root / entry["cwd"] if "cwd" in entry else config.parent,
            env={"RSMX_WORKSPACE_CONFIG": str(config), "UV_CACHE_DIR": str(config.parent / "uv-cache")},
        )

    async def test_both_plugin_launchers_share_committed_records_and_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            root = folder / "shared workspace"
            claude_root = folder / "Claude plugin cache"
            codex_root = folder / "Codex plugin cache"
            for path in (root, claude_root, codex_root):
                _provision(path)
            shutil.copytree(sys.prefix, root / ".venv", symlinks=True)
            db = root / "data" / "sqlite.db"
            initialize(db)
            config = folder / "workspace.json"
            uv = shutil.which("uv")
            self.assertIsNotNone(uv, "Run the plugin tests with uv available")
            write_binding(config, Workspace(root, db, Path(uv).resolve()))
            # Exercise the actual stdio server with deterministic indexing in the test workspace.
            (root / "rsmx" / "mcp_app.py").write_text(
                "import asyncio\nfrom unittest.mock import patch\nfrom resumx.mcp_app import main\n"
                "with patch('resumx.intake.index_single_posting'), patch('resumx.intake.start_worker'),"
                " patch('resumx.editor.index_single_posting'):\n"
                "    asyncio.run(main())\n", encoding="utf-8",
            )
            claude = self._server("packaging/claude-mcp.json", claude_root, config, placeholder="${CLAUDE_PLUGIN_ROOT}")
            codex = self._server("packaging/codex-mcp.json", codex_root, config)
            async with stdio_client(claude) as streams_a, ClientSession(*streams_a) as client_a, \
                       stdio_client(codex) as streams_b, ClientSession(*streams_b) as client_b:
                await client_a.initialize()
                await client_b.initialize()
                sentence = "Use SQL to check warehouse shipments."
                title = "Fictional shared-workspace job"
                preview = await client_a.call_tool("preview_job_posting", {"postings": [{
                    "text": sentence, "title": title, "criteria": [{
                        "kind": "requirement", "content": sentence, "source_quote": sentence,
                    }],
                }]})
                self.assertFalse(preview.isError, preview.content)
                save = await client_a.call_tool("save_job_posting", {
                    "draft_id": preview.structuredContent["draft_id"], "confirmed": True,
                })
                self.assertFalse(save.isError, save.content)
                job_id = save.structuredContent["postings"][0]["job_version_id"]
                editor = await client_b.call_tool("get_editor_data", {})
                job, = editor.structuredContent["jobs"]
                self.assertEqual((job["id"], job["title"], job["source_text"]), (job_id, title, sentence))

                career = await client_b.call_tool("preview_career_history", {
                    "source_kind": "notes", "text": sentence, "experiences": [{
                        "kind": "achievement", "content": sentence, "source_quote": sentence,
                    }],
                })
                self.assertFalse(career.isError, career.content)
                saved = await client_b.call_tool("save_career_history", {
                    "draft_id": career.structuredContent["draft_id"], "confirmed": True,
                })
                self.assertFalse(saved.isError, saved.content)
                with closing(sqlite3.connect(db)) as conn:
                    revision, = conn.execute("SELECT model_revision FROM embedding_profiles").fetchone()
                vector = struct.pack("<768f", 1, *([0] * 767))
                with patch("resumx.__main__.model_revision", return_value=revision), \
                     patch("resumx.__main__.embed", return_value=vector):
                    process_pending(db)

                match = await client_b.call_tool("run_job_match", {"job_version_id": job_id})
                self.assertFalse(match.isError, match.content)
                run_id = match.structuredContent["match_run_id"]
                self.assertEqual(match.structuredContent["criteria"][0]["status"], "supported")
                reopened = await client_a.call_tool("get_match_report", {"match_run_id": run_id})
                self.assertEqual(reopened.structuredContent, match.structuredContent)

                updated = await client_a.call_tool("save_editor_item", {
                    "kind": "job", "item": {**job, "title": "Updated shared-workspace job"},
                })
                self.assertFalse(updated.isError, updated.content)
                stale = await client_b.call_tool("save_editor_item", {
                    "kind": "job", "item": {**job, "title": "Stale edit"},
                })
                self.assertTrue(stale.isError)
                refreshed = await client_b.call_tool("get_editor_data", {})
                self.assertEqual(refreshed.structuredContent["jobs"][0]["title"], "Updated shared-workspace job")
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                marker, = conn.execute("SELECT title FROM job_posting_versions WHERE id = ?", (job_id,)).fetchone()
                target, = conn.execute("SELECT job_posting_version_id FROM match_runs WHERE id = ?", (run_id,)).fetchone()
                self.assertEqual((marker, target), (title, job_id))

            reinstall = folder / "Reinstalled Codex plugin cache"
            _provision(reinstall)
            codex = self._server("packaging/codex-mcp.json", reinstall, config)
            async with stdio_client(codex) as streams, ClientSession(*streams) as client:
                await client.initialize()
                reopened = await client.call_tool("get_match_report", {"match_run_id": run_id})
                self.assertEqual(reopened.structuredContent, match.structuredContent)
            self.assertEqual(list(claude_root.glob("data/*.db")), [])
            self.assertEqual(list(codex_root.glob("data/*.db")), [])
            self.assertEqual(list(reinstall.glob("data/*.db")), [])
