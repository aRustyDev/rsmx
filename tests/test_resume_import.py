import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from docx import Document
from mcp.shared.memory import create_connected_server_and_client_session
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from resumx.bullet_review import get_resume_bullet
from resumx.intake import IntakeService
from resumx.mcp_app import create_server
from resumx.migrate import MIGRATIONS, connect, initialize
from resumx.resume_export import export_resume
from resumx.resume_extraction import MAX_BASE64_CHARS, extract_resume
from resumx.resume_import import preview_resume_import, save_resume_import


RESUME = """Renée Example
renee@example.test | Portland, OR
Professional Summary
Builds reliable analytics systems.
Professional Experience
Data Engineer at Example Studio | 2020–Present
• Built a data warehouse
  for five teams.
• Supported a legacy dashboard.
Technical Skills: SQL, Python, sql
Education
BSc, Example University
Interests
Competitive knitting
"""


def upload(filename, raw):
    return {"filename": filename, "file_base64": base64.b64encode(raw).decode("ascii")}


class ResumeExtractionTests(TestCase):
    def test_docx_headings_tables_and_native_bullets(self):
        source = Document()
        source.sections[0].header.paragraphs[0].text = "Renée Example"
        source.add_paragraph("renee@example.test | 415-555-0188")
        source.add_heading("Summary", level=1)
        source.add_paragraph("Builds municipal software.")
        source.add_heading("Work Experience", level=1)
        source.add_heading("Software Engineer at Example", level=2)
        table = source.add_table(rows=1, cols=2)
        bullet = table.cell(0, 0).paragraphs[0]
        bullet.style = "List Bullet"
        bullet.add_run("Built a service\nfor five teams.")
        table.cell(0, 0).merge(table.cell(0, 1))
        source.add_heading("Technical Skills", level=1)
        source.add_paragraph("Python, SQL, python")
        source.add_heading("References", level=1)
        source.add_paragraph("Available on request.")
        stream = BytesIO()
        source.save(stream)

        data = extract_resume(upload("work.docx", stream.getvalue()))
        self.assertEqual(data["contact"]["full_name"], "Renée Example")
        self.assertEqual(data["contact"]["phone"], "415-555-0188")
        self.assertEqual(data["sections"]["skills"], "Python\nSQL")
        bullet, = data["bullets"]
        self.assertEqual(bullet["content"], "Built a service for five teams.")
        self.assertEqual(bullet["organization"], "Example")
        self.assertEqual(data["source_text"][bullet["source_start"]:bullet["source_end"]], bullet["source_quote"])
        self.assertTrue(any(notice["excerpt"] == "Available on request." for notice in data["notices"]))

    def test_pdf_import_continues_after_a_page_without_text(self):
        stream = BytesIO()
        pdf = canvas.Canvas(stream)
        text = pdf.beginText(80, 750)
        for line in ["Renee Example", "renee@example.test", "Summary", "Builds data systems.", "Work Experience",
                     "Engineer at Example", "- Built tooling."]:
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
        pdf.rect(100, 100, 100, 100)
        pdf.showPage()
        text = pdf.beginText(80, 750)
        text.textLine("Technical Skills")
        text.textLine("SQL | Python")
        pdf.drawText(text)
        pdf.save()

        data = extract_resume(upload("work.pdf", stream.getvalue()))
        self.assertEqual(data["contact"]["email"], "renee@example.test")
        self.assertEqual(data["bullets"][0]["content"], "Built tooling.")
        self.assertEqual(data["sections"]["skills"], "SQL\nPython")
        self.assertIn(2, [notice.get("page") for notice in data["notices"]])

        encrypted = PdfWriter(clone_from=BytesIO(stream.getvalue()))
        encrypted.encrypt("sample password")
        locked = BytesIO()
        encrypted.write(locked)
        with self.assertRaisesRegex(ValueError, "unlocked"):
            extract_resume(upload("locked.pdf", locked.getvalue()))

    def test_bad_file_inputs_and_unmapped_material(self):
        for args, message in [
            (upload("resume.pdf", b"not a PDF"), "valid PDF"),
            (upload("resume.docx", b"not Word"), "valid .docx"),
            (upload("resume.txt", b"\xff"), "UTF-8"),
            (upload("resume.rtf", b"text"), "Choose a"),
            ({"filename": "resume.txt", "file_base64": "!@"}, "base64"),
            ({"filename": "resume.txt", "file_base64": "A" * (MAX_BASE64_CHARS + 1)}, "5 MiB"),
            ({"filename": "resume.txt", "text": " ", "file_base64": "WA=="}, "either"),
        ]:
            with self.subTest(filename=args["filename"], message=message), self.assertRaisesRegex(ValueError, message):
                extract_resume(args)
        data = extract_resume(upload("resume.txt", b"Interests\nHiking and cooking."))
        self.assertTrue(data["notices"])
        self.assertFalse(data["history"])

    def test_flags_unfamiliar_plain_text_heading_and_keeps_other_sections(self):
        text = RESUME.replace("Interests\n", "\nOUTSIDE ACTIVITIES\n").replace(
            "Portland, OR", "Portland, OR | 4155550188",
        ).replace("Education\nBSc, Example University", "Education\n\nEXAMPLE STATE UNIVERSITY\nBSc in Computing")
        data = extract_resume({"filename": "resume.txt", "text": text})
        self.assertEqual(data["contact"]["phone"], "4155550188")
        self.assertEqual(data["sections"]["educational_history"], "EXAMPLE STATE UNIVERSITY\nBSc in Computing")
        self.assertEqual(data["notices"][-1]["excerpt"], "Competitive knitting")


class ResumeImportStorageTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "workspace.db"

    def test_concurrent_confirmation_restart_and_context_aware_reuse(self):
        first, second = IntakeService(self.path), IntakeService(self.path)
        source = upload("original.txt", RESUME.encode())
        drafts = [preview_resume_import(service, source) for service in (first, second)]
        self.assertTrue(all(draft["status"] == "ready" for draft in drafts))

        def save(service, draft):
            return save_resume_import(service, {"draft_id": draft["draft_id"], "confirmed": True})

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(save, service, draft) for service, draft in zip((first, second), drafts)]
            results = [future.result() for future in attempts]
        self.assertEqual({result["status"] for result in results}, {"saved", "already_imported"})
        self.assertEqual(results[0]["resume_id"], results[1]["resume_id"])
        service = IntakeService(self.path)
        duplicate = preview_resume_import(service, upload("renamed.txt", RESUME.replace("\n", "\r\n").encode()))
        self.assertEqual(duplicate["resume_id"], results[0]["resume_id"])
        edited = RESUME.replace("• Supported a legacy dashboard.", "• Supported a legacy dashboard.\n"
                                "Engineer at Another Studio | 2017–2019\n- Supported a legacy dashboard.")
        revised = save(service, preview_resume_import(service, upload("revised.txt", edited.encode())))
        self.assertNotEqual(revised["resume_id"], duplicate["resume_id"])
        self.assertEqual((revised["added_bullets"], revised["reused_bullets"]), (1, 2))
        with closing(connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM source_documents").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT count(*) FROM experience_items").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM resume_import_bullet_origins").fetchone()[0], 5)
            self.assertEqual(conn.execute("SELECT count(*) FROM resume_bullets").fetchone()[0], 3)

    def test_upgrade_reuses_existing_unlinked_bullet_and_keeps_source_spans(self):
        with patch("resumx.migrate.MIGRATIONS", MIGRATIONS[:-1]):
            initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO users (id) VALUES (1)")
            conn.execute("INSERT INTO resume_bullets (id, user_id, content) VALUES (30, 1, ?)",
                         ("Built a data warehouse for five teams.",))
        service = IntakeService(self.path)
        draft = preview_resume_import(service, {"filename": "resume.txt", "text": RESUME})
        saved = save_resume_import(service, {"draft_id": draft["draft_id"], "confirmed": True})
        self.assertEqual((saved["added_bullets"], saved["reused_bullets"]), (1, 1))
        source, = get_resume_bullet(self.path, 30)["item"]["origins"]
        self.assertEqual(source["source_quote"], RESUME[source["source_start"]:source["source_end"]])
        self.assertEqual((source["role"], source["organization"], source["dates"]),
                         ("Data Engineer", "Example Studio", "2020–Present"))

    def test_failed_changes_leave_the_draft_retryable(self):
        service = IntakeService(self.path)
        draft = preview_resume_import(service, {"filename": "resume.txt", "text": RESUME})
        args = {"draft_id": draft["draft_id"], "confirmed": True}
        with patch("resumx.resume_import.write_resume_version", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                save_resume_import(service, args)
        with closing(connect(self.path)) as conn:
            for table in ("users", "resume_bullets", "source_documents", "resume_imports"):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.assertEqual(save_resume_import(service, args)["status"], "saved")


class ResumeImportMcpTests(IsolatedAsyncioTestCase):
    async def test_review_save_export_and_confirm_experience(self):
        with TemporaryDirectory() as temporary, patch("resumx.bullet_review.start_worker") as worker:
            path = Path(temporary) / "workspace.db"
            async with create_connected_server_and_client_session(create_server(path)) as client:
                async def call(name, arguments=None):
                    result = await client.call_tool(name, arguments or {})
                    self.assertFalse(result.isError, result.content)
                    self.assertEqual(json.loads(result.content[0].text), result.structuredContent)
                    return result.structuredContent

                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertTrue(tools["preview_resume_import"].annotations.readOnlyHint)
                self.assertFalse(tools["save_resume_import"].annotations.readOnlyHint)
                invalid = await client.call_tool("preview_resume_import", {
                    "filename": "resume.txt", "text": RESUME, "file_base64": "WA==",
                })
                self.assertTrue(invalid.isError)
                data = await call("get_editor_data")
                await call("save_editor_item", {"kind": "about", "item": {**data["about"], "email": "existing@example.test"}})
                preview = await call("preview_resume_import", upload("demo.txt", RESUME.encode()))
                self.assertEqual(preview["contact_conflicts"], ["email"])
                self.assertEqual(preview["sections"]["skills"], "SQL\nPython")
                self.assertTrue(any(notice["excerpt"] == "Competitive knitting" for notice in preview["notices"]))
                self.assertEqual((await call("get_editor_data"))["bullets"], [])
                pending = {"draft_id": preview["draft_id"], "confirmed": False}
                rejected = await client.call_tool("save_resume_import", pending)
                self.assertTrue(rejected.isError)

                args = {**pending, "confirmed": True, "review": {
                    "name": "Technical résumé", "sections": {"summary": "Reviewed summary."}, "bullet_indices": [0],
                }}
                saved = await call("save_resume_import", args)
                self.assertEqual(saved, await call("save_resume_import", args))
                data = await call("get_editor_data")
                self.assertEqual(data["about"]["email"], "existing@example.test")
                self.assertEqual(data["about"]["full_name"], "Renée Example")
                self.assertEqual(data["experiences"], [])
                worker.assert_not_called()
                summary, = data["bullets"]
                self.assertEqual(summary["linked_count"], 0)
                bullet_id = summary["id"]
                bullet = (await call("get_resume_bullet", {"bullet_id": bullet_id}))["item"]
                origin, = bullet["origins"]
                self.assertEqual(origin["source_quote"], RESUME[origin["source_start"]:origin["source_end"]])
                self.assertEqual(origin["filename"], "demo.txt")

                version_id = saved["resume_version_id"]
                artifact = (await call("get_resume_version", {"resume_version_id": version_id}))["item"]
                self.assertEqual(artifact["summary"], "Reviewed summary.")
                self.assertEqual(artifact["composition"]["contact"]["email"], "renee@example.test")
                self.assertEqual(artifact["educational_history"], "BSc, Example University")
                self.assertNotIn("Competitive knitting", artifact["professional_history"])

                _, _, word = export_resume(path, version_id, "docx")
                document = Document(BytesIO(word))
                self.assertIn("renee@example.test", [p.text for p in document.paragraphs])
                self.assertEqual([p.text for p in document.paragraphs if p.style.name == "List Bullet"],
                                 ["Built a data warehouse for five teams."])
                _, _, pdf = export_resume(path, version_id, "pdf")
                self.assertIn("Built a data warehouse for five teams.", PdfReader(BytesIO(pdf)).pages[0].extract_text())

                updated = await call("save_editor_item", {"kind": "resume", "item": {**artifact, "summary": "New revision."}})
                self.assertEqual(artifact["composition"], updated["item"]["composition"])
                self.assertEqual(updated["item"]["version_no"], 2)
                duplicate = await call("preview_resume_import", {"filename": "other.txt", "text": RESUME})
                self.assertEqual(duplicate["resume_version_id"], updated["item"]["id"])

                review = {"bullet_id": bullet_id, "request_id": "review-test", "confirmed": True,
                          "new_experience": {"origin_id": origin["id"], "kind": "achievement",
                                             "content": "I implemented a shared warehouse for five analytics teams."}}
                result = await call("review_resume_bullet", review)
                self.assertEqual(result, await call("review_resume_bullet", review))
                worker.assert_called_once_with(path)
                experience, = (await call("get_editor_data"))["experiences"]
                self.assertTrue(experience["confirmed_at"])
                self.assertEqual(experience["id"], result["created_experience_id"])
                self.assertEqual(experience["source_start"], origin["source_start"])
                linked = await call("review_resume_bullet", {
                    "bullet_id": bullet_id, "request_id": "link-existing", "confirmed": True,
                    "experience_ids": [experience["id"]],
                })
                self.assertEqual(linked["item"]["linked_count"], 1)
