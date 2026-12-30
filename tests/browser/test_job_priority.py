"""Run the MCP editor in Chromium with a temporary workspace."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session
from playwright.async_api import async_playwright, expect
from pydantic import AnyUrl

from resumx.mcp_app import EDITOR_URI, create_server


PRIORITIES = ["unspecified", "required", "preferred"]
LABELS = ["Unspecified", "Required", "Preferred"]
CRITERIA = ["Respond to incidents.", "Maintain runbooks.", "Share weekly updates."]
IMPORTED_JOB = {
    "title": "Imported priority example",
    "text": "\n".join(CRITERIA),
    "source_url": "https://example.com/jobs/priority-example",
    "criteria": [
        {"kind": "responsibility", "content": CRITERIA[0], "source_quote": CRITERIA[0]},
        {"kind": "requirement", "content": CRITERIA[1], "source_quote": CRITERIA[1], "priority": "required"},
        {"kind": "requirement", "content": CRITERIA[2], "source_quote": CRITERIA[2], "priority": "preferred"},
    ],
}

# The host forwards tool calls and delivers the result of a fictional URL import.
MCP_HOST = """
([widget, importedJob]) => {
    const frame = document.querySelector("iframe");
    const send = (message) => frame.contentWindow.postMessage({jsonrpc: "2.0", ...message}, "*");
    window.addEventListener("message", async ({source, data}) => {
        if (source !== frame.contentWindow || data?.jsonrpc !== "2.0") return;
        const respond = (result) => send({id: data.id, result});
        switch (data.method) {
            case "ui/initialize":
                respond({hostContext: {locale: "en-US"}, hostCapabilities: {}});
                break;
            case "tools/call":
                respond(await callMcpTool(data.params.name, data.params.arguments));
                break;
            case "ui/message": {
                respond({});
                const result = await callMcpTool("review_imported_job_description", {posting: importedJob});
                send({method: "ui/notifications/tool-result", params: result});
                break;
            }
        }
    });
    frame.srcdoc = widget;
}
"""


def button(container, label):
    return container.get_by_role("button", name=label, exact=True)


async def open_editor(page, client, calls):
    page.set_default_timeout(10_000)
    async def call_tool(name, arguments):
        calls.append((name, arguments))
        result = await client.call_tool(name, arguments)
        return result.model_dump(mode="json", by_alias=True, exclude_none=True)

    widget, = (await client.read_resource(AnyUrl(EDITOR_URI))).contents
    await page.expose_function("callMcpTool", call_tool)
    await page.set_content('<iframe title="rsmx editor" sandbox="allow-scripts allow-forms" width="900" height="850"></iframe>')
    await page.evaluate(MCP_HOST, [widget.text, IMPORTED_JOB])
    editor = page.frame_locator('iframe[title="rsmx editor"]')
    await expect(button(editor, "Add job")).to_be_enabled()
    return editor


async def priority_picker(dialog, index):
    criterion = dialog.locator("[data-criterion]").nth(index)
    options = criterion.locator(".criterion-options")
    if await options.get_attribute("open") is None:
        await options.locator("summary").click()
    return criterion.get_by_label("Priority")


class JobPriorityBrowserTests(IsolatedAsyncioTestCase):
    async def test_manual_and_imported_priorities_survive_reopening(self):
        manual_title = "Manual priority example"
        imported_title = IMPORTED_JOB["title"]

        with TemporaryDirectory() as directory, patch("resumx.intake.index_single_posting"):
            database = Path(directory) / "jobs.sqlite3"
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch()
                async with create_connected_server_and_client_session(create_server(database)) as client:
                    calls = []
                    page = await browser.new_page(viewport={"width": 1000, "height": 900})
                    editor = await open_editor(page, client, calls)
                    dialog = editor.get_by_role("dialog")

                    await button(editor, "Add job").click()
                    await button(dialog, "Manual entry").click()
                    await dialog.get_by_label("Job title").fill(manual_title)
                    await dialog.get_by_label("Original posting text").fill("\n".join(CRITERIA))
                    for _ in CRITERIA[1:]:
                        await button(dialog, "Add criterion").click()
                    for index, content in enumerate(CRITERIA):
                        row = dialog.locator("[data-criterion]").nth(index)
                        await row.get_by_label("Criterion", exact=True).fill(content)
                        await row.get_by_label("Exact excerpt from the posting").fill(content)
                        picker = await priority_picker(dialog, index)
                        await expect(picker.locator("option:checked")).to_have_text("Unspecified")
                        if index:
                            await picker.select_option(PRIORITIES[index])

                    await button(dialog, "Save job posting").click()
                    await expect(editor.get_by_role("heading", name=manual_title, exact=True)).to_be_visible()
                    preview, = [args for name, args in calls if name == "preview_job_posting"]
                    manual_criteria = preview["postings"][0]["criteria"]
                    self.assertNotIn("priority", manual_criteria[0])
                    self.assertEqual([item["priority"] for item in manual_criteria[1:]], PRIORITIES[1:])

                    await button(editor, "rsmx home").click()
                    await button(editor, "Add job").click()
                    await button(dialog, "Import").click()
                    await dialog.get_by_label("Source").select_option("url")
                    await dialog.get_by_label("Job posting URL").fill(IMPORTED_JOB["source_url"])
                    await button(dialog, "Ask assistant to import").click()
                    await expect(dialog).to_have_accessible_name("Review imported job")
                    for index, label in enumerate(LABELS):
                        picker = await priority_picker(dialog, index)
                        await expect(picker.locator("option:checked")).to_have_text(label)
                    await button(dialog, "Save job posting").click()
                    await expect(editor.get_by_role("heading", name=imported_title, exact=True)).to_be_visible()
                    await page.close()

                # A new page and server instance can only reopen jobs from SQLite.
                async with create_connected_server_and_client_session(create_server(database)) as client:
                    page = await browser.new_page(viewport={"width": 1000, "height": 900})
                    editor = await open_editor(page, client, [])
                    records = await client.call_tool("get_editor_data", {})
                    self.assertFalse(records.isError, records.content)
                    for title in (manual_title, imported_title):
                        with self.subTest(title=title):
                            job, = [item for item in records.structuredContent["jobs"] if item["title"] == title]
                            self.assertEqual([item["priority"] for item in job["criteria"]], PRIORITIES)
                            await editor.locator("#list").get_by_text(title, exact=True).click()
                            await expect(editor.get_by_role("heading", name=title, exact=True)).to_be_visible()
                            await button(editor, "Criteria").click()
                            await expect(editor.locator(".job-priority")).to_have_text(LABELS)
                            await button(editor, "rsmx home").click()
                    await page.close()
                await browser.close()
