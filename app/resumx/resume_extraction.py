"""Extract reviewable résumé fields from local documents."""

import base64
import binascii
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from lxml.etree import XMLSyntaxError

from .resume_editor import CONTACT_FIELDS


MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_BASE64_CHARS = 4 * ((MAX_FILE_BYTES + 2) // 3)
MAX_TEXT_CHARS = 256 * 1024
MAX_PDF_PAGES = 40
MAX_DOCX_BYTES = 32 * 1024 * 1024
FILE_TYPES = {".pdf", ".docx", ".txt"}

SECTION_NAMES = {
    "contact": ("contact", "contact information", "contact info"),
    "about_me": ("about", "about me", "personal profile"),
    "summary": ("summary", "professional summary", "career summary", "summary / intro",
                "profile", "professional profile", "career profile", "objective", "career objective"),
    "skills": ("skills", "technical skills", "core skills", "core competencies",
               "skills / abilities / tags", "technologies", "tools and technologies"),
    "professional_history": ("experience", "work experience", "professional experience", "professional history",
                             "employment", "employment history", "work history", "career history",
                             "relevant experience", "selected experience", "projects", "personal projects",
                             "selected projects", "technical projects", "volunteer experience", "leadership experience"),
    "educational_history": ("education", "educational history", "education and training", "academic background",
                            "academic history", "academic qualifications"),
}
SECTIONS_BY_HEADING = {heading: key for key, names in SECTION_NAMES.items() for heading in names}
UNMAPPED_HEADINGS = {"awards", "honors", "honours", "awards and honors", "interests", "hobbies", "references",
                     "publications", "patents", "certifications", "licenses", "memberships", "languages",
                     "affiliations", "additional information", "personal details", "other information"}
PROJECT_HEADINGS = {"projects", "personal projects", "selected projects", "technical projects"}
BULLET = re.compile(r"^\s*(?:[•●◦▪‣∙·\uf0b7\uf0a7]\s*|[-–—*+]\s+|\d{1,2}[.)]\s+)(?=\S)")
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[^\W\d_]{2,}", re.UNICODE)
PHONE = re.compile(r"(?:\+?\d{10,15}|(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)|\d{2,4})[ .-]"
                   r"\d[\d .-]{4,}\d)(?:\s*(?:x|ext\.?)\s*\d+)?", re.I)
WEB = re.compile(r"(?:https?://|www\.|linkedin\.com/|github\.com/)\S+", re.I)
CITY = re.compile(r"[^\W\d_][\w .’'-]+,\s*(?:[A-Z]{2,3}|[A-Z][\w .’'-]+)(?:\s+\d{4,6})?$")
MONTH = (r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
         r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+)?")
YEAR = r"(?:19|20)\d{2}(?:-\d{2})?"
DATE_RANGE = re.compile(rf"\b{MONTH}{YEAR}\s*(?:[–—-]|\bto\b)\s*(?:{MONTH}{YEAR}|present|current|now)\b", re.I)
ROLE = re.compile(r"\b(engineer|developer|manager|director|analyst|specialist|designer|consultant|"
                  r"coordinator|assistant|intern|lead|researcher|scientist|officer|architect|technician|"
                  r"administrator|supervisor|associate|president|founder|educator|teacher|writer)\b", re.I)
CONTACT_LABELS = {"name": "full_name", "full name": "full_name", "email": "email", "e-mail": "email",
                  "phone": "phone", "mobile": "phone", "tel": "phone", "location": "location", "address": "location",
                  "website": "website", "portfolio": "website", "linkedin": "website", "github": "website"}


def text_key(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def _notice(code, message, excerpt="", **location):
    return {"code": code, "message": message, **location, "excerpt": excerpt[:220]}


def _pdf_text(data):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if not data.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF file.")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Choose an unlocked copy of the PDF.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError(f"Choose a PDF with at most {MAX_PDF_PAGES} pages.")
    except (PyPdfError, OSError, KeyError, TypeError, RecursionError) as error:
        raise ValueError("The PDF could not be opened. Try exporting a new copy.") from error

    pages, notices = [], []
    for number, page in enumerate(reader.pages, 1):
        try:
            contents = page.get_contents()
            if contents is not None and len(contents.get_data()) > MAX_DOCX_BYTES:
                raise ValueError("Page contents are too large.")
            text = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
        except (PyPdfError, ValueError, TypeError, KeyError, IndexError, NotImplementedError, RecursionError):
            notices.append(_notice("unreadable_pdf_page", f"Page {number} could not be read.", page=number))
            continue
        if text.strip():
            pages.append(text.strip("\n"))
        else:
            notices.append(_notice("empty_pdf_page",
                                   f"Page {number} has no readable text. It may be scanned or blank.", page=number))
        if sum(map(len, pages)) > MAX_TEXT_CHARS:
            raise ValueError("The extracted résumé text is too long. Choose a shorter document.")
    return "\n\n".join(pages), notices


def _word_paragraphs(container):
    for item in container.iter_inner_content():
        if isinstance(item, Table):
            seen = set()
            for row in item.rows:
                for cell in row.cells:
                    if cell._tc not in seen:
                        seen.add(cell._tc)
                        yield from _word_paragraphs(cell)
        else:
            yield item


def _word_numbering(paragraph):
    style = paragraph.style
    formatting = paragraph._p.pPr
    if formatting is not None and formatting.numPr is not None and formatting.numPr.numId is not None:
        return formatting.numPr.numId.val != 0
    return style is not None and (style.name.startswith(("List Bullet", "List Number"))
                                  or (style.element.pPr is not None and style.element.pPr.numPr is not None))


def _word_text(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 512 or sum(entry.file_size for entry in entries) > MAX_DOCX_BYTES:
                raise ValueError("Choose a Word file with a smaller document package.")
        document = Document(BytesIO(data))
        lines = []
        for paragraph in _word_paragraphs(document):
            value = paragraph.text
            for hyperlink in paragraph.hyperlinks:
                label = hyperlink.text.strip().casefold()
                if label in ("linkedin", "github", "portfolio", "website") and WEB.fullmatch(hyperlink.url):
                    value = value.replace(hyperlink.text, hyperlink.url, 1)
            style = paragraph.style
            formatting = paragraph._p.pPr
            heading = re.fullmatch(r"Heading (\d)", style.name) if style is not None else None
            outline = formatting.find(qn("w:outlineLvl")) if formatting is not None else None
            if value.strip() and _word_numbering(paragraph) and BULLET.match(value) is None:
                value = "• " + value.replace("\n", "\n  ")
            elif value.strip() and (heading is not None or outline is not None):
                level = int(heading[1]) if heading else min(6, 1 + int(outline.get(qn("w:val"), "0")))
                value = "#" * level + " " + value
            lines.append(value)
        notices = []
        if document.element.xpath(".//w:drawing | .//w:pict | .//w:txbxContent"):
            notices.append(_notice("word_graphics", "Images or text boxes may contain text that could not be read."))
        # A résumé may put its contact block in a Word header. Read distinct headers in order.
        headers, seen_parts = [], set()
        for section in document.sections:
            for header in (section.first_page_header, section.header, section.even_page_header):
                if header.is_linked_to_previous or header.part.partname in seen_parts:
                    continue
                seen_parts.add(header.part.partname)
                headers.extend(paragraph.text for paragraph in _word_paragraphs(header) if paragraph.text.strip())
        return "\n".join([*headers, *lines]), notices
    except (BadZipFile, XMLSyntaxError, KeyError, OSError, AttributeError, TypeError, RuntimeError, RecursionError) as error:
        raise ValueError("The Word file could not be opened. Choose a valid .docx file.") from error


def _input(args):
    filename = PurePosixPath(args["filename"].replace("\\", "/")).name.strip()
    suffix = PurePosixPath(filename).suffix.casefold()
    if suffix not in FILE_TYPES or not filename or any(ord(char) < 32 for char in filename):
        raise ValueError("Choose a .pdf, .docx, or .txt résumé.")
    if ("file_base64" in args) == ("text" in args):
        raise ValueError("Provide either the file bytes or the extracted text.")
    if "text" in args:
        return filename, args["text"], None, []
    try:
        encoded = args["file_base64"]
        if len(encoded) > MAX_BASE64_CHARS:
            raise ValueError("Choose a file 5 MiB or smaller.")
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, UnicodeError) as error:
        raise ValueError("The upload did not contain valid base64 file data.") from error
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Choose a file 5 MiB or smaller.")
    if suffix == ".pdf":
        text, notices = _pdf_text(data)
    elif suffix == ".docx":
        text, notices = _word_text(data)
    else:
        try:
            text, notices = data.decode("utf-8-sig"), []
        except UnicodeError as error:
            raise ValueError("Choose a plain-text file encoded as UTF-8.") from error
    return filename, text, sha256(data).hexdigest(), notices


def _heading(line, section, top):
    name, colon, inline = line.partition(":")
    marked = name.lstrip().startswith("#")
    label = name.strip().strip("#").strip()
    lowered = text_key(label).casefold()
    if lowered in SECTIONS_BY_HEADING:
        return SECTIONS_BY_HEADING[lowered], label, inline.strip()
    nested_history = section == "professional_history" and (
        name.lstrip().startswith("##") or DATE_RANGE.search(label) or ROLE.search(label)
    )
    if lowered in UNMAPPED_HEADINGS or (marked and not top and not nested_history):
        return "unmapped", label, inline.strip()
    return None, "", ""


def _contact_value(part, allow_name):
    label, colon, value = part.partition(":")
    explicit = CONTACT_LABELS.get(label.strip().casefold()) if colon else None
    if explicit in ("full_name", "location") and value.strip():
        return explicit, value.strip()
    for field, pattern in (("email", EMAIL), ("website", WEB), ("phone", PHONE)):
        if explicit and explicit != field:
            continue
        match = pattern.fullmatch((value if explicit else part).strip().rstrip(",;"))
        if match and (field != "phone" or 7 <= sum(char.isdigit() for char in match[0].split("x")[0]) <= 19):
            found = match[0]
            return field, "https://" + found if field == "website" and "://" not in found else found
    if not explicit and CITY.fullmatch(part) and not ROLE.search(part):
        return "location", part
    words = part.split()
    if (allow_name and not explicit and 2 <= len(words) <= 5 and not ROLE.search(part)
            and all(re.fullmatch(r"[^\W\d_][^\W\d_’'.-]*(?:[’'-][^\W\d_]+)*\.?", word) for word in words)
            and (part.istitle() or part.isupper())):
        return "full_name", part
    return None, ""


def _read_contact_line(value, contacts, notices, start, allow_name):
    parts = re.split(r"\s*[|•·]\s*|\s+\t+\s*| {3,}", value)
    for index, part in enumerate(parts):
        part = part.strip()
        if not part:
            continue
        field, found = _contact_value(part, allow_name and index == 0)
        if field is None:
            notices.append(_notice("unplaced_contact", "This header or contact detail needs review.", part,
                                   source_start=start))
        elif contacts[field] and contacts[field] != found:
            notices.append(_notice("extra_contact", f"An additional {field.replace('_', ' ')} needs review.",
                                   part, source_start=start))
        else:
            contacts[field] = found


def skill_lines(text):
    seen, entries = set(), []
    for line in text.splitlines():
        line = BULLET.sub("", line).strip()
        category, colon, skills = line.partition(":")
        if not colon or not skills.strip():
            category, skills = "", line
        for value in re.split(r"\s*[,;|•·]\s*", skills):
            if not value.strip():
                continue
            key = text_key(value).casefold()
            if key not in seen:
                seen.add(key)
                entries.append(f"{category.strip()}: {value.strip()}" if category else value.strip())
    return "\n".join(entries)


def _bullet_context(section, headers):
    context = "\n".join(headers)
    raw_dates = DATE_RANGE.search(context)
    dates = raw_dates[0] if raw_dates else None
    role = organization = None
    for header in headers:
        label, separator, value = header.partition(":")
        if separator and label.casefold().strip() in ("role", "title", "position"):
            role = value.strip()
        elif separator and label.casefold().strip() in ("employer", "employer name", "organization", "company"):
            organization = value.strip()
        elif ROLE.search(header):
            labels = [value for part in re.split(r"\s+(?:at|@)\s+|\s*\|\s*", header, flags=re.I)
                      if (value := DATE_RANGE.sub("", part).strip(" ,|–—-"))]
            role_label = next((value for value in labels if ROLE.search(value)), None)
            role = role or role_label
            if len(labels) == 2 and role_label:
                organization = organization or next((value for value in labels if value != role_label), None)
    # Wording can recur under different jobs or projects. Keep the surrounding header in its identity.
    key = text_key(context).casefold() or ("projects" if section.casefold() in PROJECT_HEADINGS else "")
    return {"section": section, "context": context, "context_key": key,
            "role": role or None, "organization": organization or None, "dates": dates}


def _history_heading(line):
    return (line.startswith("#") or bool(DATE_RANGE.search(line))
            or bool(re.match(r"^(role|employer|title|position|organization|company|dates)\s*:", line, re.I))
            or (len(line.split()) <= 9 and bool(ROLE.search(line)) and line[-1:] not in ".!?"))


def _isolated_heading(line, section, following):
    if section == "educational_history" and re.search(
        r"\b(university|college|institute|academy|school|bachelor|master|degree|certificate)\b", line, re.I,
    ):
        return False
    if section == "professional_history" and (
        _history_heading(line) or BULLET.match(following) or _history_heading(following.strip())
    ):
        return False
    label = line.rstrip(":").strip()
    return (2 <= len(label.split()) <= 6 and not BULLET.match(line)
            and bool(re.fullmatch(r"[^\W\d_][\w &/’-]*", label))
            and (label.isupper() or line.endswith(":")))


def _parse(text, notices):
    contact = dict.fromkeys(CONTACT_FIELDS, "")
    sections = {key: [] for key in ("about_me", "summary", "skills", "educational_history")}
    history, bullets, headers = [], [], []
    section, section_label = "contact", "Header"
    lines = [(match.start(), match[0]) for match in re.finditer(r"[^\n]+", text) if match[0].strip()]
    previous_end = 0
    active_bullet = None
    project_heading = None
    for number, (start, raw) in enumerate(lines, 1):
        value = raw.strip()
        same_paragraph = "\n\n" not in text[previous_end:start].replace(" ", "").replace("\t", "")
        previous_end = start + len(raw)
        heading, label, inline = _heading(value, section, number == 1)
        following = lines[number][1] if number < len(lines) else ""
        if (not heading and not same_paragraph and section not in ("contact", "unmapped", "skills")
                and _isolated_heading(value, section, following)):
            heading, label = "unmapped", value.rstrip(":").strip()
        if heading:
            section, section_label = heading, label
            active_bullet = None
            headers = []
            project_heading = label if heading == "professional_history" and label.casefold() in PROJECT_HEADINGS else None
            if not inline:
                if heading == "unmapped":
                    notices.append(_notice("unsupported_section", f"Review the “{label}” section.", value,
                                           section=label, source_start=start))
                continue
            start += raw.index(":") + 1
            raw = raw[raw.index(":") + 1:]
            value = inline
        if section == "unmapped":
            notices.append(_notice("unsupported_detail", f"Could not place this content from “{section_label}”.",
                                   value, section=section_label, source_start=start))
        elif section == "contact":
            _read_contact_line(value.lstrip("#").strip(), contact, notices, start,
                               not contact["full_name"] and number <= 2)
        elif section != "professional_history":
            sections[section].append(value)
        else:
            if project_heading:
                history.append({"text": project_heading})
                project_heading = None
            marker = BULLET.match(raw)
            if marker:
                # Keep the exact span against the extracted source text, including wrapped lines.
                content = raw[marker.end():].strip()
                active_bullet = {"index": len(bullets), "content": content, "source_start": start + marker.end(),
                                 "source_end": start + len(raw.rstrip()), **_bullet_context(section_label, headers)}
                bullets.append(active_bullet)
                history.append({"bullet_index": active_bullet["index"]})
            elif (active_bullet and same_paragraph and len(raw) - len(raw.lstrip()) >= 2
                  and not _history_heading(value)):
                active_bullet["content"] += " " + value
                active_bullet["source_end"] = start + len(raw.rstrip())
            else:
                if active_bullet:
                    headers = []
                previous_text = history[-1].get("text", "") if history else ""
                if not headers or _history_heading(value) or (same_paragraph and previous_text in headers
                                                               and len(value.split()) <= 8 and not value.endswith(".")):
                    cleaned = value.lstrip("#").strip()
                    if _history_heading(value) or (not headers and len(value.split()) <= 8 and not value.endswith(".")):
                        headers.append(cleaned)
                history.append({"text": value.lstrip("#").strip()})
                active_bullet = None

    for bullet in bullets:
        bullet["source_quote"] = text[bullet["source_start"]:bullet["source_end"]]
    fields = {key: "\n".join(values) for key, values in sections.items()}
    fields["skills"] = skill_lines(fields["skills"])
    return {"contact": contact, "sections": fields, "history": history, "bullets": bullets}


def extract_resume(args):
    filename, text, file_digest, notices = _input(args)
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if not text.strip():
        detail = " ".join(notice["message"] for notice in notices)
        raise ValueError(detail or "The file has no readable text. Choose a text-based résumé.")
    if len(text) > MAX_TEXT_CHARS or "\0" in text:
        raise ValueError("Choose a readable résumé with a smaller amount of text.")
    result = _parse(text, notices)
    canonical = "\n".join(BULLET.sub("• ", re.sub(r"^\s*#{1,6}\s+", "", line)) for line in text.splitlines())
    content_digest = sha256(text_key(canonical).encode("utf-8")).hexdigest()
    return {"filename": filename, "name": PurePosixPath(filename).stem, "source_text": text,
            "file_digest": file_digest, "content_digest": content_digest, "notices": notices, **result}
