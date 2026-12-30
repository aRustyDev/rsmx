import struct
from unittest import IsolatedAsyncioTestCase
from unittest.mock import ANY, patch

from mcp.shared.exceptions import McpError
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import AnyUrl

from resumx.mcp_app import (
    EDITOR_URI,
    EXPERIENCE_RESOURCE_URI,
    EXPERIENCE_TOOL_NAME,
    EXPORT_TOOL_NAME,
    JOB_REPORT_URI,
    MIME_TYPE,
    RESOURCE_URI,
    TOOL_NAME,
    create_server,
)
from resumx.paths import PUBLIC_DIR


class MatchReportTests(IsolatedAsyncioTestCase):
    async def test_widget_resources_embed_shared_and_view_assets(self):
        theme_css = (PUBLIC_DIR / "css" / "theme.css").read_text(encoding="utf-8")
        theme_js = (PUBLIC_DIR / "js" / "theme.js").read_text(encoding="utf-8")
        views = {
            RESOURCE_URI: "match_report",
            EXPERIENCE_RESOURCE_URI: "experience_report",
            JOB_REPORT_URI: "job_match_report",
            EDITOR_URI: "editor",
        }
        async with create_connected_server_and_client_session(create_server()) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(tools["open_resumx_editor"].meta["ui"]["resourceUri"], EDITOR_URI)
            self.assertEqual(tools["review_imported_job_description"].meta["ui"]["resourceUri"], EDITOR_URI)
            for uri, view in views.items():
                with self.subTest(view=view):
                    widget, = (await client.read_resource(AnyUrl(uri))).contents
                    view_css = (PUBLIC_DIR / "css" / f"{view}.css").read_text(encoding="utf-8")
                    view_js = (PUBLIC_DIR / "js" / f"{view}.js").read_text(encoding="utf-8")
                    self.assertEqual(widget.mimeType, MIME_TYPE)
                    self.assertLess(widget.text.index(theme_css), widget.text.index(view_css))
                    self.assertLess(widget.text.index(theme_js), widget.text.index(view_js))
                    self.assertNotIn('href="../css/', widget.text)
                    self.assertNotIn('src="../js/', widget.text)

    async def test_tool_and_widget_use_the_same_fictional_report(self):
        def fixture_embedding(text, _model):
            if "restaurant" in text:
                return struct.pack("<768f", 0.0, 1.0, *([0.0] * 766))
            return struct.pack("<768f", 1.0, *([0.0] * 767))

        with (
            patch("resumx.__main__.model_revision", return_value=ANY),
            patch("resumx.__main__.embed", side_effect=fixture_embedding) as embed,
        ):
            async with create_connected_server_and_client_session(create_server()) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(tools.keys(), {TOOL_NAME, EXPERIENCE_TOOL_NAME, EXPORT_TOOL_NAME,
                    "preview_job_posting", "save_job_posting", "preview_career_history",
                    "save_career_history", "run_job_match", "get_match_report",
                    "open_resumx_editor", "get_editor_data", "save_editor_item",
                    "review_imported_job_description", "get_job_version", "get_resume_version",
                    "preview_resume_import", "save_resume_import", "get_resume_bullet", "review_resume_bullet"})
                tool = tools[TOOL_NAME]
                self.assertTrue(tool.annotations.readOnlyHint)
                uri = AnyUrl(tool.meta["ui"]["resourceUri"])
                widget, = (await client.read_resource(uri)).contents
                self.assertEqual(str(uri), RESOURCE_URI)
                self.assertEqual(widget.mimeType, MIME_TYPE)
                self.assertIn("ui/notifications/tool-result", widget.text)

                invalid = await client.call_tool(TOOL_NAME, {"database_path": "data/resumx.sqlite3"})
                self.assertTrue(invalid.isError)
                self.assertEqual(embed.call_count, 0)
                with self.assertRaises(McpError):
                    await client.read_resource(AnyUrl("file:///data/resumx.sqlite3"))

                result = await client.call_tool(TOOL_NAME)
                self.assertFalse(result.isError, result.content)
                self.assertTrue(result.structuredContent["fictional"])
                first, second = result.structuredContent["candidates"]
                self.assertEqual(first["name"], "Data analyst")
                self.assertLess(first["distance"], second["distance"])
                self.assertIn(first["evidence"], result.content[0].text)
                self.assertEqual(embed.call_count, 3)

    async def test_experience_tool_returns_exact_ranks_and_document_text(self):
        def fixture_embedding(text, _model):
            if "kitchen" in text:
                x, y = 0.0, 1.0
            elif "spreadsheets" in text:
                x, y = 0.6, 0.8
            else:
                x, y = 1.0, 0.0
            return struct.pack("<768f", x, y, *([0.0] * 766))

        with (
            patch("resumx.__main__.model_revision", return_value=ANY),
            patch("resumx.__main__.embed", side_effect=fixture_embedding) as embed,
        ):
            async with create_connected_server_and_client_session(create_server()) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                tool = tools[EXPERIENCE_TOOL_NAME]
                self.assertTrue(tool.annotations.readOnlyHint)
                self.assertEqual(tool.meta["ui"]["resourceUri"], EXPERIENCE_RESOURCE_URI)
                self.assertEqual(tool.meta["openai/outputTemplate"], EXPERIENCE_RESOURCE_URI)
                urls = {str(resource.uri) for resource in (await client.list_resources()).resources}
                self.assertEqual(urls, {RESOURCE_URI, EXPERIENCE_RESOURCE_URI, "ui://resumx/job-match-report.html", "ui://resumx/editor.html"})
                widget, = (await client.read_resource(AnyUrl(EXPERIENCE_RESOURCE_URI))).contents
                self.assertEqual(widget.mimeType, MIME_TYPE)
                self.assertIn("Experience rankings", widget.text)
                self.assertIn("ui/notifications/tool-result", widget.text)

                invalid = await client.call_tool(EXPERIENCE_TOOL_NAME, {"criterion": "Custom data"})
                self.assertTrue(invalid.isError)
                self.assertEqual(embed.call_count, 0)

                result = await client.call_tool(EXPERIENCE_TOOL_NAME)
                self.assertFalse(result.isError, result.content)
                report = result.structuredContent
                self.assertTrue(report["fictional"])
                self.assertEqual(report["profile_key"], "embeddinggemma-2-text-768-v1")
                self.assertEqual(report["dimensions"], 768)
                entries = report["experiences"]
                self.assertEqual([entry["experience_id"] for entry in entries], [2, 3, 1])
                for rank, (entry, distance) in enumerate(zip(entries, (0, 0.4, 1), strict=True), start=1):
                    self.assertAlmostEqual(entry["distance"], distance)
                    self.assertIn(f"{rank}. {distance:.6f} — {entry['content']}", result.content[0].text)

                prompts = [call.args[0] for call in embed.call_args_list]
                self.assertEqual(prompts[0], f"task: search result | query: {report['criterion']}")
                self.assertEqual(prompts[1:], [f"title: none | text: {entry['content']}" for entry in sorted(
                    entries, key=lambda entry: entry["experience_id"],
                )])
