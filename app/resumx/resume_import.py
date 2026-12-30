"""Review and save a résumé source, its composed version, and sourced bullets."""

from contextlib import closing

from .intake import S, SAVE_SCHEMA, _owner, obj
from .migrate import connect, initialize
from .resume_editor import CONTACT_FIELDS, read_contact, write_contact, write_resume_version
from .resume_extraction import MAX_BASE64_CHARS, MAX_TEXT_CHARS, extract_resume, skill_lines, text_key


PREVIEW_SCHEMA = {
    **obj({
        "filename": {**S, "maxLength": 255},
        "file_base64": {**S, "maxLength": MAX_BASE64_CHARS},
        "text": {**S, "maxLength": MAX_TEXT_CHARS},
    }, ("filename",)),
    "oneOf": [{"required": ["file_base64"]}, {"required": ["text"]}],
}
REVIEW_SECTIONS = ("about_me", "summary", "educational_history", "skills")
SAVE_RESUME_IMPORT_SCHEMA = {
    **SAVE_SCHEMA,
    "properties": {
        **SAVE_SCHEMA["properties"],
        "review": obj({
            "name": {**S, "maxLength": 255},
            "contact": obj({key: {"type": "string", "maxLength": 500} for key in CONTACT_FIELDS}),
            "sections": obj({key: {"type": "string", "maxLength": MAX_TEXT_CHARS} for key in REVIEW_SECTIONS}),
            "bullet_indices": {"type": "array", "items": {"type": "integer", "minimum": 0}, "uniqueItems": True},
        }),
    },
}
IMPORT_KIND = "resume_import"


def _existing_import(conn, owner, draft):
    return conn.execute("""
        SELECT i.id AS import_id, i.source_document_id, v.resume_id, (
            SELECT latest.id FROM resume_versions AS latest
            WHERE latest.user_id = v.user_id AND latest.resume_id = v.resume_id
            ORDER BY latest.version_no DESC LIMIT 1
        ) AS resume_version_id
        FROM resume_imports AS i
        JOIN resume_versions AS v ON v.user_id = i.user_id AND v.id = i.resume_version_id
        WHERE i.user_id = ? AND (i.file_digest = ? OR i.content_digest = ?)
        ORDER BY i.file_digest IS ? DESC
        LIMIT 1
    """, (owner, draft["file_digest"], draft["content_digest"], draft["file_digest"])).fetchone()


def _contact_conflicts(existing, incoming):
    return [key for key in CONTACT_FIELDS if existing[key] and incoming[key]
            and text_key(existing[key]).casefold() != text_key(incoming[key]).casefold()]


def _valid_content(contact, sections, history):
    return any(contact.values()) or any(sections.values()) or bool(history)


def preview_resume_import(intake, args):
    draft = extract_resume(args)
    initialize(intake.path)
    with closing(connect(intake.path)) as conn:
        conn.execute("BEGIN")
        owner = _owner(conn)
        existing = _existing_import(conn, owner, draft)
        conflicts = _contact_conflicts(read_contact(conn, owner), draft["contact"])
    preview = {key: draft[key] for key in ("filename", "name", "contact", "sections", "bullets", "history", "notices")}
    preview["bullets"] = [{key: value for key, value in bullet.items() if key != "context_key"}
                          for bullet in draft["bullets"]]
    if conflicts:
        preview["contact_conflicts"] = conflicts
    if existing:
        return {"status": "already_imported", **dict(existing), "notices": draft["notices"]}
    if not _valid_content(draft["contact"], draft["sections"], draft["history"]):
        return {"status": "nothing_to_import", "notices": draft["notices"]}
    preview_state = intake._preview(IMPORT_KIND, draft, [])
    return {"status": "ready", "draft_id": preview_state["draft_id"], "expires_at": preview_state["expires_at"],
            **preview}


def _apply_review(draft, review):
    name = review.get("name", draft["name"]).strip()
    if not name or "\0" in name:
        raise ValueError("Enter a name for the résumé.")
    contact = {**draft["contact"], **review.get("contact", {})}
    sections = {**draft["sections"], **review.get("sections", {})}
    if any("\0" in value for value in (*contact.values(), *sections.values())):
        raise ValueError("Résumé fields must contain readable text.")
    contact = {key: value.strip() for key, value in contact.items()}
    sections = {key: value.strip() for key, value in sections.items()}
    sections["skills"] = skill_lines(sections["skills"])
    indices = review.get("bullet_indices", range(len(draft["bullets"])))
    if any(type(index) is not int or not 0 <= index < len(draft["bullets"]) for index in indices):
        raise ValueError("Choose bullets from the reviewed résumé.")
    indices = set(indices)
    history = [block for block in draft["history"] if "text" in block or block["bullet_index"] in indices]
    if not _valid_content(contact, sections, history):
        raise ValueError("Keep at least one extracted résumé field or bullet.")
    return name, contact, sections, history


def _existing_bullets(conn, owner):
    by_identity, unused = {}, {}
    for row in conn.execute("""
        SELECT b.id, b.content, o.context_key, EXISTS (
            SELECT 1 FROM resume_bullet_sources AS e
            WHERE e.user_id = b.user_id AND e.bullet_id = b.id
        ) AS linked
        FROM resume_bullets AS b
        LEFT JOIN resume_import_bullet_origins AS o ON o.user_id = b.user_id AND o.bullet_id = b.id
        WHERE b.user_id = ? ORDER BY b.id
    """, (owner,)):
        content_key = text_key(row["content"]).casefold()
        if row["context_key"] is not None:
            by_identity.setdefault((content_key, row["context_key"]), row["id"])
        elif not row["linked"]:
            unused.setdefault(content_key, []).append(row["id"])
        else:
            # A legacy verified bullet already has its own evidence. Reuse it only
            # for an import with no competing role or project context.
            by_identity.setdefault((content_key, ""), row["id"])
    return by_identity, unused


def _compose_history(conn, owner, draft, history):
    by_identity, unused = _existing_bullets(conn, owner)
    composed, origins, placed = [], [], set()
    added, reused = 0, 0
    for block in history:
        if "text" in block:
            composed.append(block)
            continue
        bullet = draft["bullets"][block["bullet_index"]]
        key = text_key(bullet["content"]).casefold(), bullet["context_key"]
        bullet_id = by_identity.get(key)
        created = False
        if bullet_id is None:
            eligible = unused.pop(key[0], [])
            if len(eligible) == 1:
                bullet_id = eligible[0]
            else:
                bullet_id = conn.execute("""
                    INSERT INTO resume_bullets (user_id, content) VALUES (?, ?) RETURNING id
                """, (owner, bullet["content"])).fetchone()[0]
                created = True
            by_identity[key] = bullet_id
        origins.append((bullet_id, bullet))
        if bullet_id in placed:
            continue
        placed.add(bullet_id)
        composed.append({"bullet_id": bullet_id})
        if created:
            added += 1
        else:
            reused += 1
    return composed, origins, added, reused


def _write_import(conn, owner, draft, review, draft_id):
    existing = _existing_import(conn, owner, draft)
    if existing:
        return {"status": "already_imported", **dict(existing), "added_bullets": 0, "reused_bullets": 0,
                "contact_fields_filled": [], "contact_conflicts": [], "notices": draft["notices"]}
    name, contact, sections, history = _apply_review(draft, review)
    composed, origins, added, reused = _compose_history(conn, owner, draft, history)
    source_id = conn.execute("""
        SELECT id FROM source_documents WHERE user_id = ? AND kind = 'resume' AND content = ?
        ORDER BY id LIMIT 1
    """, (owner, draft["source_text"])).fetchone()
    if source_id is None:
        source_id = conn.execute("""
            INSERT INTO source_documents (user_id, kind, content) VALUES (?, 'resume', ?) RETURNING id
        """, (owner, draft["source_text"])).fetchone()
    version = write_resume_version(conn, owner, {
        "name": name, "profile": "general", "creation_token": "resume-import/" + draft_id, **sections,
        "composition": {"contact": contact, "history": composed},
    })
    import_id = conn.execute("""
        INSERT INTO resume_imports (user_id, content_digest, file_digest, filename, resume_version_id, source_document_id)
        VALUES (?, ?, ?, ?, ?, ?) RETURNING id
    """, (owner, draft["content_digest"], draft["file_digest"], draft["filename"], version["id"], source_id[0])).fetchone()[0]
    conn.executemany("""
        INSERT INTO resume_import_bullet_origins (
            user_id, import_id, bullet_id, ordinal, source_start, source_end, section, context_key,
            context, role, organization, dates
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, ((owner, import_id, bullet_id, *[bullet[key] for key in (
        "index", "source_start", "source_end", "section", "context_key", "context", "role", "organization", "dates",
    )]) for bullet_id, bullet in origins))

    current = read_contact(conn, owner)
    filled = [key for key in CONTACT_FIELDS if contact[key] and not current[key]]
    if filled:
        write_contact(conn, owner, {**current, **{key: contact[key] for key in filled}})
    return {"status": "saved", "import_id": import_id, "resume_id": version["resume_id"],
            "resume_version_id": version["id"], "source_document_id": source_id[0],
            "added_bullets": added, "reused_bullets": reused, "contact_fields_filled": filled,
            "contact_conflicts": _contact_conflicts(current, contact), "notices": draft["notices"]}


def save_resume_import(intake, args):
    return intake._save(IMPORT_KIND, args,
                        lambda conn, owner, draft: _write_import(conn, owner, draft, args.get("review", {}), args["draft_id"]))
