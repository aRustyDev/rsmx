import base64
from contextlib import closing
from io import BytesIO
from pathlib import Path
import tempfile
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from docx import Document
from mcp.shared.memory import create_connected_server_and_client_session

from resumx.mcp_app import EXPORT_TOOL_NAME, create_server
from resumx.migrate import connect, initialize
from resumx.resume_export import DOCX_MIME, PDF_MIME


def seed_versions(conn):
    conn.executescript(r"""
        INSERT INTO users(id) VALUES (1);
        INSERT INTO resumes(id, user_id, name) VALUES (1, 1, '../Résumé: Platform');
        INSERT INTO resume_intros(id, user_id, content) VALUES (1, 1, 'Renée Example');
        INSERT INTO resume_versions(id, user_id, resume_id, version_no, intro_id, rendered_text)
        VALUES (41, 1, 1, 1, 1, 'Index snapshot only'),
               (42, 1, 1, 2, NULL, 'Newer version only');
        INSERT INTO resume_bullets(id, user_id, content)
        VALUES (1, 1, 'Led R&D – released <v2>'),
               (2, 1, 'Built the platform'),
               (3, 1, 'Unselected résumé bullet');
        INSERT INTO experience_items(id, user_id, kind, content)
        VALUES (1, 1, 'achievement', 'Raw experience evidence');
        INSERT INTO resume_bullet_sources(user_id, bullet_id, experience_id) VALUES (1, 1, 1);
        INSERT INTO resume_version_bullets(user_id, resume_version_id, ordinal, bullet_id)
        VALUES (1, 41, 1, 1), (1, 41, 0, 2);
        INSERT INTO organizations(id, user_id, name) VALUES (1, 1, 'Université Démo');
        INSERT INTO credentials(id, user_id, kind, name, issuer_organization_id)
        VALUES (1, 1, 'degree', 'BSc', 1),
               (2, 1, 'certificate', 'Certificate in Data Engineering', NULL);
        INSERT INTO resume_version_credentials(user_id, resume_version_id, ordinal, credential_id)
        VALUES (1, 41, 1, 1), (1, 41, 0, 2);
    """)


class ResumeExportTests(IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "test.sqlite3"
        initialize(self.path)

    async def test_editor_lists_saved_versions_and_exports_a_selected_version(self):
        with closing(connect(self.path)) as conn:
            seed_versions(conn)
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(tools[EXPORT_TOOL_NAME].meta["ui"]["visibility"], ["app"])
            self.assertTrue(tools[EXPORT_TOOL_NAME].annotations.readOnlyHint)
            data = (await client.call_tool("get_editor_data")).structuredContent
            self.assertEqual(data["resume_versions"], [
                {"id": 42, "name": "../Résumé: Platform", "version_no": 2},
                {"id": 41, "name": "../Résumé: Platform", "version_no": 1},
            ])
            for format_name, mime_type in (("docx", DOCX_MIME), ("pdf", PDF_MIME)):
                with self.subTest(format=format_name):
                    result = await client.call_tool(EXPORT_TOOL_NAME, {
                        "resume_version_id": 41, "format": format_name,
                    })
                    self.assertFalse(result.isError, result.content)
                    file, = result.content
                    self.assertEqual(file.type, "resource")
                    self.assertEqual(str(file.resource.uri), f"file:///resume-platform-v1.{format_name}")
                    self.assertEqual(file.resource.mimeType, mime_type)
                    data = base64.b64decode(file.resource.blob, validate=True)
                    if format_name == "pdf":
                        self.assertTrue(data.startswith(b"%PDF-"))
                        continue
                    document = Document(BytesIO(data))
                    self.assertEqual([(p.style.name, p.text) for p in document.paragraphs], [
                        ("Normal", "Renée Example"),
                        ("List Bullet", "Built the platform"),
                        ("List Bullet", "Led R&D – released <v2>"),
                        ("Heading 1", "Credentials"),
                        ("Normal", "Certificate in Data Engineering"),
                        ("Normal", "BSc, Université Démo"),
                    ])

    async def test_contact_and_resume_revisions_through_mcp(self):
        with closing(connect(self.path)) as conn:
            seed_versions(conn)
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            async def call(name, arguments=None):
                result = await client.call_tool(name, arguments or {})
                self.assertFalse(result.isError, result.content)
                return result.structuredContent

            data = await call("get_editor_data")
            contact = data["about"]
            self.assertEqual(contact["email"], "")
            contact = (await call("save_editor_item", {"kind": "about", "item": {
                **contact, "full_name": "Renée Example", "email": "renee@example.com",
            }}))["item"]
            self.assertEqual((await call("get_editor_data"))["about"], contact)
            self.assertEqual(len(data["resumes"]), 1)
            self.assertEqual([v["id"] for v in data["resumes"][0]["versions"]], [42, 41])

            read_args = {"resume_version_id": 42}
            old = (await call("get_resume_version", read_args))["item"]
            self.assertTrue(old["legacy_text"])
            self.assertEqual(old["summary"], "Newer version only")
            draft = {
                **old, "profile": "academic",
                "about_me": "Renée Example",
                "professional_history": "Built the platform",
                "educational_history": "BSc",
                "skills": "Python, Delivery",
            }
            save = {"kind": "resume", "item": draft}
            saved = (await call("save_editor_item", save))["item"]
            self.assertEqual(saved["version_no"], 3)
            self.assertEqual(saved["summary"], old["summary"])
            self.assertEqual((await call("get_resume_version", read_args))["item"], old)
            stale = await client.call_tool("save_editor_item", save)
            self.assertTrue(stale.isError)
            self.assertIn("This record changed", stale.content[0].text)
            unchanged = (await call("save_editor_item", {"kind": "resume", "item": saved}))["item"]
            self.assertEqual(unchanged["id"], saved["id"])
            result = await client.call_tool(EXPORT_TOOL_NAME, {
                "resume_version_id": saved["id"], "format": "docx",
            })
            self.assertFalse(result.isError)
            document = Document(BytesIO(base64.b64decode(result.content[0].resource.blob)))
            self.assertEqual([p.text for p in document.paragraphs], [
                "Renée Example", "Summary / intro", "Newer version only", "Professional history",
                "Built the platform", "Educational history", "BSc", "Skills / abilities / tags", "Python, Delivery",
            ])

    async def test_targeted_profile_requires_a_saved_job_version(self):
        with closing(connect(self.path)) as conn:
            conn.executescript("""
                INSERT INTO users(id) VALUES(1);
                INSERT INTO source_documents(id, user_id, kind, content)
                    VALUES(10, 1, 'job_posting', 'Build reliable rollout tooling.');
                INSERT INTO job_postings(id, user_id) VALUES(10, 1);
                INSERT INTO job_posting_versions(
                    id, user_id, job_posting_id, version_no, source_document_id, extraction_revision, title
                ) VALUES(11, 1, 10, 1, 10, 'fixture', 'Reliability Engineer'),
                        (12, 1, 10, 2, 10, 'fixture', 'Senior Reliability Engineer');
            """)
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            draft = {"name": "Reliability", "profile": "targeted", "creation_token": "targeted-draft"}
            for target, message in ((None, "Choose a saved job"), (999, "The selected job is unavailable")):
                rejected = await client.call_tool("save_editor_item", {"kind": "resume", "item": {
                    **draft, "target_job_version_id": target,
                }})
                self.assertTrue(rejected.isError)
                self.assertIn(message, rejected.content[0].text)
            data = await client.call_tool("get_editor_data")
            self.assertEqual(data.structuredContent["resumes"], [])

            saved = await client.call_tool("save_editor_item", {"kind": "resume", "item": {
                **draft, "target_job_version_id": 11,
            }})
            self.assertFalse(saved.isError, saved.content)
            item = saved.structuredContent["item"]
            self.assertEqual(item["target_job_version_id"], 11)
            self.assertEqual(item["target_job_revision"], 1)
            rejected = await client.call_tool("save_editor_item", {"kind": "resume", "item": {
                **item, "target_job_version_id": None,
            }})
            self.assertTrue(rejected.isError)
            self.assertIn("Choose a saved job", rejected.content[0].text)

            general = await client.call_tool("save_editor_item", {"kind": "resume", "item": {
                **item, "profile": "general", "target_job_version_id": None,
            }})
            self.assertFalse(general.isError, general.content)
            self.assertEqual(general.structuredContent["item"]["version_no"], 2)
            self.assertIsNone(general.structuredContent["item"]["target_job_version_id"])

    async def test_empty_workspace_resume_creation_can_be_retried(self):
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            request = {"kind": "resume", "item": {
                "name": "First résumé", "profile": "general", "creation_token": "test-attempt-1",
            }}
            first = await client.call_tool("save_editor_item", request)
            again = await client.call_tool("save_editor_item", request)
            self.assertFalse(first.isError, first.content)
            self.assertFalse(again.isError, again.content)
            self.assertEqual(again.structuredContent, first.structuredContent)
            records = (await client.call_tool("get_editor_data")).structuredContent
            self.assertEqual(len(records["resumes"]), 1)
            self.assertEqual(len(records["resumes"][0]["versions"]), 1)

    async def test_legacy_text_export_preserves_line_breaks_and_reports_pdf_font_errors(self):
        with closing(connect(self.path)) as conn, conn:
            seed_versions(conn)
            conn.execute("UPDATE resume_versions SET rendered_text = ? WHERE id = 42",
                         ("Example résumé\r\n\r\n李 Example",))
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            result = await client.call_tool(EXPORT_TOOL_NAME, {"resume_version_id": 42, "format": "docx"})
            self.assertFalse(result.isError, result.content)
            document = Document(BytesIO(base64.b64decode(result.content[0].resource.blob)))
            self.assertEqual([p.text for p in document.paragraphs], ["Example résumé\n\n李 Example"])
            result = await client.call_tool(EXPORT_TOOL_NAME, {"resume_version_id": 42, "format": "pdf"})
            self.assertTrue(result.isError)
            self.assertIn("Choose Word instead.", result.content[0].text)

    async def test_empty_workspace_and_invalid_requests(self):
        async with create_connected_server_and_client_session(create_server(self.path)) as client:
            data = (await client.call_tool("get_editor_data")).structuredContent
            self.assertEqual(data["resume_versions"], [])
            result = await client.call_tool(EXPORT_TOOL_NAME, {"resume_version_id": 41, "format": "docx"})
            self.assertTrue(result.isError)
            self.assertEqual(result.content[0].text, "Résumé version was not found.")
            for arguments in (
                {"resume_version_id": 1, "format": "txt"},
                {"resume_version_id": 0, "format": "pdf"},
                {"resume_version_id": 1, "format": "pdf", "database_path": "other.sqlite3"},
            ):
                self.assertTrue((await client.call_tool(EXPORT_TOOL_NAME, arguments)).isError)

    async def test_foreign_and_missing_versions_have_the_same_error(self):
        with closing(connect(self.path)) as conn, conn:
            seed_versions(conn)
            conn.executescript("""
                INSERT INTO users(id) VALUES (2);
                INSERT INTO resumes(id, user_id, name) VALUES (2, 2, 'Another owner');
                INSERT INTO resume_versions(id, user_id, resume_id, version_no, rendered_text)
                VALUES (43, 2, 2, 1, 'Another owner’s résumé');
            """)
        # Exercise the owner-scoped lookup even though Resumx normally rejects a multi-owner workspace.
        with patch("resumx.resume_export._owner", return_value=1):
            async with create_connected_server_and_client_session(create_server(self.path)) as client:
                for version_id in (43, 44):
                    result = await client.call_tool(EXPORT_TOOL_NAME, {
                        "resume_version_id": version_id, "format": "docx",
                    })
                    self.assertTrue(result.isError)
                    self.assertEqual(result.content[0].text, "Résumé version was not found.")
