"""Local stdio MCP server for rsmx reports and editing."""

import asyncio
import base64
import json

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import McpError
from pydantic import AnyUrl

from .__main__ import demo_experience_report, demo_match_report
from .paths import PUBLIC_DIR


TOOL_NAME = "show_fictional_match_report"
RESOURCE_URI = "ui://resumx/fictional-match-report.html"
EXPERIENCE_TOOL_NAME = "show_fictional_experience_report"
EXPERIENCE_RESOURCE_URI = "ui://resumx/fictional-experience-report.html"
MIME_TYPE = "text/html;profile=mcp-app"
WIDGET_PATH = PUBLIC_DIR / "html" / "match_report.html"
EXPERIENCE_WIDGET_PATH = PUBLIC_DIR / "html" / "experience_report.html"
JOB_REPORT_URI = "ui://resumx/job-match-report.html"
JOB_REPORT_PATH = PUBLIC_DIR / "html" / "job_match_report.html"
EDITOR_URI = "ui://resumx/editor.html"
EDITOR_PATH = PUBLIC_DIR / "html" / "editor.html"
EXPORT_TOOL_NAME = "export_resume"
REAL_TOOL_NAMES = {
    "preview_job_posting", "save_job_posting", "preview_career_history",
    "save_career_history", "run_job_match", "get_match_report",
    "open_resumx_editor", "get_editor_data", "save_editor_item", "review_imported_job_description",
    "get_resume_version", "get_job_version",
    "preview_resume_import", "save_resume_import", "get_resume_bullet", "review_resume_bullet",
}


def _render_widget(path):
    """Inline local assets so the MCP host can render a self-contained resource."""
    html = path.read_text(encoding="utf-8")
    is_report = path != EDITOR_PATH
    for name in ("theme", path.stem):
        assets = (
            ("css", "style", f'<link rel="stylesheet" href="../css/{name}.css">'),
            ("js", "script", f'<script src="../js/{name}.js"></script>'),
        )
        for folder, tag, reference in assets:
            if html.count(reference) != 1:
                raise ValueError(f"Expected one {name}.{folder} reference in {path.name}")
            source = (PUBLIC_DIR / folder / f"{name}.{folder}").read_text(encoding="utf-8")
            attributes = ' id="report-styles"' if is_report and name == path.stem and tag == "style" else ""
            html = html.replace(reference, f"<{tag}{attributes}>\n{source}</{tag}>", 1)
    if is_report:
        html = _embed_report_workspace(html)
    return html


def _embed_report_workspace(html):
    """Preload the editor so Home can switch views within the report's MCP connection."""
    workspace = EDITOR_PATH.read_text(encoding="utf-8")
    markup = workspace.split("<!-- workspace-markup:start -->", 1)[1].split("<!-- workspace-markup:end -->", 1)[0]
    styles = (PUBLIC_DIR / "css" / "editor.css").read_text(encoding="utf-8")
    report_script = (PUBLIC_DIR / "js" / "report_view.js").read_text(encoding="utf-8")
    editor_script = (PUBLIC_DIR / "js" / "editor.js").read_text(encoding="utf-8")

    html = html.replace("</head>", f'<style id="workspace-styles" media="not all">\n{styles}</style>\n</head>', 1)
    html = html.replace("</main>", f'</main>\n<div id="workspace-shell" hidden>{markup}</div>', 1)
    html = html.replace('<script src="../js/report_view.js"></script>', f"<script>\n{report_script}</script>", 1)
    return html.replace("</body>", f"<script>\n{editor_script}</script>\n</body>", 1)


def _real_tools():
    from .bullet_review import BULLET_READ_SCHEMA, BULLET_REVIEW_SCHEMA
    from .intake import CAREER_PREVIEW_SCHEMA, IMPORTED_JOB_SCHEMA, JOB_PREVIEW_SCHEMA, SAVE_SCHEMA
    from .editor import EDITOR_READ_SCHEMA, EDITOR_SAVE_SCHEMA, JOB_READ_SCHEMA
    from .resume_editor import RESUME_READ_SCHEMA
    from .resume_import import PREVIEW_SCHEMA, SAVE_RESUME_IMPORT_SCHEMA

    definitions = [
        ("preview_job_posting", "Preview job postings", "Validate proposed posting fields and source excerpts for review.", JOB_PREVIEW_SCHEMA, True),
        ("save_job_posting", "Save job postings", "Save a reviewed job posting draft after user confirmation.", SAVE_SCHEMA, False),
        ("preview_career_history", "Preview career history", "Validate proposed career facts and source excerpts for review.", CAREER_PREVIEW_SCHEMA, True),
        ("save_career_history", "Save career history", "Save a reviewed career history draft after user confirmation.", SAVE_SCHEMA, False),
        ("run_job_match", "Match career history to a job", "Save a criterion-by-criterion report using confirmed career evidence.",
         {"type": "object", "properties": {"job_version_id": {"type": "integer", "minimum": 1}, "as_of_date": {"type": "string", "format": "date"}}, "required": ["job_version_id"], "additionalProperties": False}, False),
        ("get_match_report", "Open a saved match report", "Read a previously saved criterion-by-criterion report.",
         {"type": "object", "properties": {"match_run_id": {"type": "integer", "minimum": 1}}, "required": ["match_run_id"], "additionalProperties": False}, True),
        ("open_resumx_editor", "Open the rsmx editor", "Open an interactive window to edit jobs, career history, and résumés.", EDITOR_READ_SCHEMA, True),
        ("review_imported_job_description", "Review an imported job description",
         "Open an unsaved review of a job posting already read with a browser tool. "
         "Supply the source URL, original posting text, title, and criteria with exact source excerpts.",
         IMPORTED_JOB_SCHEMA, True),
        ("get_editor_data", "Load editor data", "Load saved jobs, career records, contact details, and résumés for the editor.", EDITOR_READ_SCHEMA, True),
        ("get_job_version", "Read a job posting version", "Load a saved posting revision, its criteria, and its original source.", JOB_READ_SCHEMA, True),
        ("get_resume_version", "Read a résumé version", "Load the sections, profile, and target job for a saved résumé version.", RESUME_READ_SCHEMA, True),
        ("preview_resume_import", "Preview a résumé import",
         "Extract reviewable data from an uploaded PDF, DOCX, or UTF-8 TXT résumé. Send its filename and base64 bytes, "
         "or the original extracted text. Review the fields, source excerpts, and notices before saving.", PREVIEW_SCHEMA, True),
        ("save_resume_import", "Save a reviewed résumé import",
         "After user confirmation, save the reviewed résumé draft, contact fields, and reusable bullets. "
         "Optionally send corrected fields and the source indices of included bullets.", SAVE_RESUME_IMPORT_SCHEMA, False),
        ("get_resume_bullet", "Read a résumé bullet", "Read a saved bullet, its original résumé excerpts, and its confirmed Experience links.",
         BULLET_READ_SCHEMA, True),
        ("review_resume_bullet", "Confirm résumé bullet evidence",
         "After user confirmation, link a bullet to existing confirmed Experience or create and link a sourced Experience entry. "
         "Reuse the same request ID when retrying a review.", BULLET_REVIEW_SCHEMA, False),
        ("save_editor_item", "Save editor changes", "Save a job, career record, contact details, or a new résumé version.", EDITOR_SAVE_SCHEMA, False),
    ]
    return [types.Tool(
        name=name, title=title, description=description, inputSchema=schema,
        annotations=types.ToolAnnotations(readOnlyHint=read_only, openWorldHint=False),
        _meta={"ui": {"resourceUri": JOB_REPORT_URI}, "openai/outputTemplate": JOB_REPORT_URI}
        if name in {"run_job_match", "get_match_report"} else
        {"ui": {"resourceUri": EDITOR_URI}, "openai/outputTemplate": EDITOR_URI}
        if name in {"open_resumx_editor", "review_imported_job_description"} else None,
    ) for name, title, description, schema, read_only in definitions] + [types.Tool(
        name=EXPORT_TOOL_NAME,
        title="Export a résumé",
        description="Generate a downloadable Word or PDF file for a saved résumé version.",
        inputSchema={
            "type": "object",
            "properties": {
                "resume_version_id": {"type": "integer", "minimum": 1, "maximum": 2**63 - 1},
                "format": {"enum": ["docx", "pdf"]},
            },
            "required": ["resume_version_id", "format"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
        _meta={"ui": {"visibility": ["app"]}},
    )]


def _call_real_tool(intake, database_path, name, arguments):
    if name == "preview_resume_import":
        from .resume_import import preview_resume_import
        return preview_resume_import(intake, arguments)
    if name == "save_resume_import":
        from .resume_import import save_resume_import
        return save_resume_import(intake, arguments)
    if name == "get_resume_bullet":
        from .bullet_review import get_resume_bullet
        return get_resume_bullet(database_path, arguments["bullet_id"])
    if name == "review_resume_bullet":
        from .bullet_review import review_resume_bullet
        return review_resume_bullet(database_path, arguments)
    if name == "get_job_version":
        from .editor import get_job_version
        return get_job_version(database_path, arguments["job_version_id"])
    if name == "get_resume_version":
        from .resume_editor import get_resume_version
        return get_resume_version(database_path, arguments["resume_version_id"])
    if name == "review_imported_job_description":
        from .intake import review_imported_job_description
        return review_imported_job_description(arguments)
    if name in {"open_resumx_editor", "get_editor_data", "save_editor_item"}:
        from .editor import get_editor_data, save_editor_item
        if name == "save_editor_item":
            return save_editor_item(database_path, arguments["kind"], arguments["item"])
        return get_editor_data(database_path)
    if name in {"preview_job_posting", "save_job_posting", "preview_career_history", "save_career_history"}:
        return getattr(intake, name)(arguments)

    from .intake import resolve_owner
    from .matching import get_match_report, run_job_match

    user_id = resolve_owner(database_path)
    if name == "get_match_report":
        return get_match_report(database_path, user_id, arguments["match_run_id"])
    result = run_job_match(database_path, user_id, arguments["job_version_id"], arguments.get("as_of_date"))
    if result.get("status") == "indexing_pending":
        from .worker import start_worker
        start_worker(database_path)
    return result


def create_server(database_path=None):
    from .__main__ import DATABASE
    from .intake import IntakeService
    database_path = database_path or DATABASE
    intake = IntakeService(database_path)
    widgets = {
        RESOURCE_URI: _render_widget(WIDGET_PATH),
        EXPERIENCE_RESOURCE_URI: _render_widget(EXPERIENCE_WIDGET_PATH),
        JOB_REPORT_URI: _render_widget(JOB_REPORT_PATH),
        EDITOR_URI: _render_widget(EDITOR_PATH),
    }
    server = Server("rsmx", version="0.1.0")

    @server.list_tools()
    async def list_tools():
        return [types.Tool(
            name=TOOL_NAME,
            title="Show the fictional résumé match report",
            description="Rank two fictional résumés against one fictional job requirement. "
                        "Show the read-only comparison and the evidence behind each result.",
            inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
            _meta={"ui": {"resourceUri": RESOURCE_URI}, "openai/outputTemplate": RESOURCE_URI},
        ), types.Tool(
            name=EXPERIENCE_TOOL_NAME,
            title="Show the fictional experience ranking",
            description="Match a fictional job criterion against three fictional experience entries. "
                        "Show every entry and its exact cosine distance using local EmbeddingGemma 2.",
            inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
            _meta={
                "ui": {"resourceUri": EXPERIENCE_RESOURCE_URI},
                "openai/outputTemplate": EXPERIENCE_RESOURCE_URI,
            },
        )] + _real_tools()

    @server.list_resources()
    async def list_resources():
        return [types.Resource(
            uri=AnyUrl(RESOURCE_URI), name="fictional-match-report", mimeType=MIME_TYPE,
        ), types.Resource(
            uri=AnyUrl(EXPERIENCE_RESOURCE_URI), name="fictional-experience-report", mimeType=MIME_TYPE,
        ), types.Resource(
            uri=AnyUrl(JOB_REPORT_URI), name="job-match-report", mimeType=MIME_TYPE,
        ), types.Resource(
            uri=AnyUrl(EDITOR_URI), name="resumx-editor", mimeType=MIME_TYPE,
        )]

    @server.read_resource()
    async def read_resource(uri):
        if str(uri) not in widgets:
            raise McpError(types.ErrorData(code=-32002, message="Resource not found"))
        return [ReadResourceContents(content=widgets[str(uri)], mime_type=MIME_TYPE)]

    @server.call_tool()
    async def call_tool(name, arguments):
        if name == EXPORT_TOOL_NAME:
            from .resume_export import export_resume
            filename, media_type, document = await asyncio.to_thread(
                export_resume, database_path, arguments["resume_version_id"], arguments["format"],
            )
            return types.CallToolResult(content=[types.EmbeddedResource(
                type="resource",
                resource=types.BlobResourceContents(
                    uri=AnyUrl(f"file:///{filename}"),
                    mimeType=media_type,
                    blob=base64.b64encode(document).decode("ascii"),
                ),
            )])
        if name in REAL_TOOL_NAMES:
            result = await asyncio.to_thread(_call_real_tool, intake, database_path, name, arguments)
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))],
                structuredContent=result,
            )
        if name == EXPERIENCE_TOOL_NAME:
            report = await asyncio.to_thread(demo_experience_report)
            lines = [
                f"Fictional experience ranking · {report['job_title']}",
                f"Job criterion: {report['criterion']}",
                f"Profile: {report['profile_key']} ({report['dimensions']} dimensions)",
                "Exact cosine distances are shown to six decimal places. Lower is closer.",
            ]
            for rank, experience in enumerate(report["experiences"], start=1):
                lines.append(f"{rank}. {experience['distance']:.6f} — {experience['content']}")
            return types.CallToolResult(
                content=[types.TextContent(type="text", text="\n".join(lines))],
                structuredContent=report,
            )

        if name != TOOL_NAME:
            raise ValueError("Unknown rsmx tool.")

        report = await asyncio.to_thread(demo_match_report)
        lines = [
            f"Fictional match report · {report['job_title']}",
            f"Requirement: {report['criterion']}",
            "Lower cosine distance indicates a closer match.",
        ]
        for rank, candidate in enumerate(report["candidates"], start=1):
            lines.append(f"{rank}. {candidate['name']} ({candidate['distance']:.4f}) — {candidate['evidence']}")
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="\n".join(lines))],
            structuredContent=report,
        )

    return server


async def main():
    server = create_server()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
