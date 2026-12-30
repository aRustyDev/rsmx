"""Render one saved résumé version as a download."""

from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
import reportlab
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate

from .intake import _owner
from .migrate import connect, initialize
from .resume_editor import composed_paragraphs, read_composition, section_paragraphs


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
PDF_FONT_DIR = Path(reportlab.__file__).with_name("fonts")
PDF_REGULAR = TTFont("ResumxVera", str(PDF_FONT_DIR / "Vera.ttf"))
PDF_BOLD = TTFont("ResumxVeraBold", str(PDF_FONT_DIR / "VeraBd.ttf"))
pdfmetrics.registerFont(PDF_REGULAR)
pdfmetrics.registerFont(PDF_BOLD)


@dataclass(frozen=True)
class ResumeVersion:
    name: str
    version_no: int
    intro: str | None
    bullets: tuple[str, ...]
    credentials: tuple[str, ...]
    rendered_text: str
    sections: dict | None = None
    composition: dict | None = None

    def paragraphs(self):
        if self.composition is not None:
            yield from composed_paragraphs(self.sections, self.composition)
            return
        if self.sections is not None:
            if any(self.sections.values()):
                yield from section_paragraphs(self.sections)
            else:
                yield "body", self.rendered_text
            return
        if not (self.intro or self.bullets or self.credentials):
            yield "body", self.rendered_text
            return
        if self.intro:
            yield "body", self.intro
        for bullet in self.bullets:
            yield "bullet", bullet
        if self.credentials:
            yield "heading", "Credentials"
            for credential in self.credentials:
                yield "body", credential


def _read_version(conn, owner, version_id):
    version = conn.execute("""
        SELECT r.name, v.version_no, v.rendered_text, i.content AS intro
        FROM resume_versions v
        JOIN resumes r ON r.user_id = v.user_id AND r.id = v.resume_id
        LEFT JOIN resume_intros i ON i.user_id = v.user_id AND i.id = v.intro_id
        WHERE v.user_id = ? AND v.id = ?
    """, (owner, version_id)).fetchone()
    if version is None:
        raise ValueError("Résumé version was not found.")
    sections = conn.execute("""
        SELECT about_me, summary, professional_history, educational_history, skills
        FROM resume_version_details WHERE user_id = ? AND resume_version_id = ?
    """, (owner, version_id)).fetchone()
    if sections is not None:
        return ResumeVersion(version["name"], version["version_no"], None, (), (),
                             version["rendered_text"], dict(sections), read_composition(conn, owner, version_id))
    bullets = conn.execute("""
        SELECT b.content FROM resume_version_bullets vb
        JOIN resume_bullets b ON b.user_id = vb.user_id AND b.id = vb.bullet_id
        WHERE vb.user_id = ? AND vb.resume_version_id = ?
        ORDER BY vb.ordinal
    """, (owner, version_id))
    credentials = conn.execute("""
        SELECT c.name, o.name AS issuer FROM resume_version_credentials vc
        JOIN credentials c ON c.user_id = vc.user_id AND c.id = vc.credential_id
        LEFT JOIN organizations o ON o.user_id = c.user_id AND o.id = c.issuer_organization_id
        WHERE vc.user_id = ? AND vc.resume_version_id = ?
        ORDER BY vc.ordinal
    """, (owner, version_id))
    return ResumeVersion(
        version["name"], version["version_no"], version["intro"],
        tuple(row["content"] for row in bullets),
        tuple(f"{row['name']}, {row['issuer']}" if row["issuer"] else row["name"]
              for row in credentials),
        version["rendered_text"],
    )


def _render_docx(version):
    document = Document()
    document.core_properties.title = version.name
    document.core_properties.author = ""
    section = document.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(1)
    section.left_margin = section.right_margin = Inches(1)
    styles = {"body": "Normal", "bullet": "List Bullet", "heading": "Heading 1"}
    for kind, style_name in styles.items():
        style = document.styles[style_name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(15 if kind == "heading" else 12)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.rPr.rFonts
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attribute}"), None)
        style.paragraph_format.line_spacing = 1.1
        style.paragraph_format.space_after = Pt(6)
    for kind, text in version.paragraphs():
        document.add_paragraph(text.replace("\r\n", "\n").replace("\r", "\n"), styles[kind])
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _render_pdf(version):
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=letter, title=version.name, author="")
    body = ParagraphStyle(
        "Body", fontName=PDF_REGULAR.fontName, fontSize=12, leading=15, spaceAfter=6,
    )
    bullet = ParagraphStyle(
        "Bullet", parent=body, leftIndent=16, bulletIndent=2,
        bulletFontName=PDF_REGULAR.fontName, bulletFontSize=10,
    )
    heading = ParagraphStyle(
        "Heading", parent=body, fontName=PDF_BOLD.fontName, fontSize=15, leading=18,
        spaceBefore=8, keepWithNext=True,
    )
    styles = {"body": body, "bullet": bullet, "heading": heading}
    paragraphs = []
    for kind, text in version.paragraphs():
        text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
        font = PDF_BOLD if kind == "heading" else PDF_REGULAR
        if any(character != "\n" and ord(character) not in font.face.charToGlyph for character in text):
            raise ValueError("The PDF font cannot render some characters in this résumé. Choose Word instead.")
        paragraphs.append(Paragraph(
            escape(text).replace("\n", "<br/>"), styles[kind],
            bulletText="•" if kind == "bullet" else None,
        ))
    document.build(paragraphs)
    return output.getvalue()


def export_resume(path, resume_version_id, format_name):
    """Return the filename, media type, and bytes for the requested version."""
    initialize(path)
    with closing(connect(path)) as conn:
        conn.execute("BEGIN")
        version = _read_version(conn, _owner(conn), resume_version_id)
    name = unicodedata.normalize("NFKD", version.name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80].rstrip("-") or "resume"
    filename = f"{slug}-v{version.version_no}.{format_name}"
    if format_name == "docx":
        return filename, DOCX_MIME, _render_docx(version)
    if format_name == "pdf":
        return filename, PDF_MIME, _render_pdf(version)
    raise ValueError("Choose Word (.docx) or PDF (.pdf).")
