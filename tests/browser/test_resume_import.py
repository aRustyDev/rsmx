"""Exercise résumé import and evidence review through the editor’s MCP bridge."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session
from playwright.async_api import async_playwright, expect

from resumx.mcp_app import create_server
from test_job_priority import button, open_editor


RESUME = """Morgan Example
morgan@example.test
Summary
Built reliable data products.
Work Experience
Software Engineer at Example Studio | 2020–Present
- Built a pipeline.
- Maintained a dashboard.
Technical Skills: Python, SQL, python
Interests
Community theatre
"""


class ResumeImportBrowserTests(IsolatedAsyncioTestCase):
    async def test_upload_review_compose_and_confirm_bullet_evidence(self):
        with (TemporaryDirectory() as temporary, patch("resumx.bullet_review.start_worker"),
              patch("resumx.intake.index_single_posting")):
            path = Path(temporary) / "workspace.db"
            async with (async_playwright() as playwright,
                        create_connected_server_and_client_session(create_server(path)) as client):
                browser = await playwright.chromium.launch()
                posting = await client.call_tool("preview_job_posting", {"postings": [{
                    "text": "Build data pipelines.", "title": "Pipeline Engineer",
                    "criteria": [{"kind": "requirement", "content": "Build data pipelines.",
                                  "source_quote": "Build data pipelines."}],
                }]})
                saved_job = await client.call_tool("save_job_posting", {
                    "draft_id": posting.structuredContent["draft_id"], "confirmed": True,
                })
                self.assertFalse(saved_job.isError, saved_job.content)
                page = await browser.new_page(viewport={"width": 1000, "height": 900})
                calls = []
                editor = await open_editor(page, client, calls)
                dialog = editor.get_by_role("dialog")
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                await button(editor, "Resume").click()
                await button(editor, "Import résumé").click()
                await dialog.get_by_label("Résumé file").set_input_files({
                    "name": "sample.txt", "mimeType": "text/plain", "buffer": RESUME.encode(),
                })
                await button(dialog, "Preview résumé").click()
                await expect(dialog).to_have_accessible_name("Review imported résumé")
                await expect(dialog.get_by_text("Community theatre")).to_be_visible()
                await expect(dialog.get_by_label("Technical skills")).to_have_value("Python\nSQL")
                await dialog.get_by_label("Résumé name").fill("Data résumé")
                await dialog.get_by_label("Maintained a dashboard.").uncheck()
                await button(dialog, "Import résumé").click()
                await expect(editor.get_by_role("heading", name="Data résumé", exact=True)).to_be_visible()
                await button(editor, "Contact info").click()
                await expect(editor.get_by_label("Email")).to_have_value("morgan@example.test")
                await button(editor, "Professional history").click()
                await expect(editor.get_by_text("Built a pipeline.", exact=True)).to_be_visible()
                await expect(editor.get_by_text("Maintained a dashboard.", exact=True)).to_have_count(0)
                await editor.get_by_label("History text").fill("Engineer at Example Studio")
                await button(editor, "Save new version").click()
                await expect(editor.locator("#status")).to_contain_text("Version 2 saved")
                await expect(editor.get_by_text("Built a pipeline.", exact=True)).to_be_visible()

                await button(editor, "rsmx home").click()
                await button(editor, "Import résumé").click()
                await dialog.get_by_label("Résumé file").set_input_files({
                    "name": "renamed.txt", "mimeType": "text/plain", "buffer": RESUME.encode(),
                })
                await button(dialog, "Preview résumé").click()
                await expect(dialog.get_by_text("This résumé has already been imported.")).to_be_visible()
                await button(dialog, "Open saved résumé").click()
                await expect(editor.get_by_role("heading", name="Data résumé", exact=True)).to_be_visible()
                await button(editor, "rsmx home").click()

                await button(editor, "Jobs").click()
                await button(editor, "Pipeline Engineer").click()
                await button(editor, "Apply").click()
                await dialog.get_by_label("Starting point").select_option(label="Use default · Data résumé")
                await button(dialog, "Create résumé").click()
                await expect(editor.get_by_role("heading", name="Pipeline Engineer résumé", exact=True)).to_be_visible()
                await button(editor, "Professional history").click()
                await expect(editor.get_by_text("Built a pipeline.", exact=True)).to_be_visible()
                await button(editor, "rsmx home").click()
                await button(editor, "Me").click()
                await button(editor, "Bullets").click()
                await editor.get_by_role("button", name="Built a pipeline. Needs review").click()
                await button(editor, "Create Experience").click()
                await editor.get_by_label("Type").select_option("achievement")
                await editor.get_by_label("What did you do?").fill("I built a pipeline that validated nightly source data.")
                await button(editor, "Confirm Experience links").click()
                await expect(editor.locator("#status")).to_contain_text("Experience saved and linked.")
                await expect(editor.get_by_role("list", name="Linked Experience")).to_contain_text(
                    "I built a pipeline that validated nightly source data."
                )
                self.assertEqual(sum(name == "save_resume_import" for name, _ in calls), 1)
                self.assertEqual(errors, [])
                await browser.close()
