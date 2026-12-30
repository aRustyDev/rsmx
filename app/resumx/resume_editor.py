"""Workspace contact details and immutable résumé section revisions."""

from contextlib import closing
import json

from .intake import _owner
from .migrate import connect, immediate_transaction, initialize


CONTACT_FIELDS = ("full_name", "email", "phone", "location", "website")
RESUME_PROFILES = ("general", "targeted", "academic")
RESUME_SECTIONS = {
    "about_me": "About me",
    "summary": "Summary / intro",
    "professional_history": "Professional history",
    "educational_history": "Educational history",
    "skills": "Skills / abilities / tags",
}
RESUME_READ_SCHEMA = {
    "type": "object",
    "properties": {"resume_version_id": {"type": "integer", "minimum": 1, "maximum": 2**63 - 1}},
    "required": ["resume_version_id"],
    "additionalProperties": False,
}


def read_contact(conn, owner):
    from .editor import _revision

    row = conn.execute("""
        SELECT full_name, email, phone, location, website
        FROM user_contact_details WHERE user_id = ?
    """, (owner,)).fetchone()
    contact = dict(row) if row else dict.fromkeys(CONTACT_FIELDS, "")
    return {**contact, "revision": _revision(contact)}


def _text(item, key):
    value = item.get(key)
    if value is None:
        return ""
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{key.replace('_', ' ').capitalize()} must be text.")
    return value.strip()


def save_contact(path, item):
    initialize(path)
    with closing(connect(path)) as conn, immediate_transaction(conn):
        owner = _owner(conn, create=True)
        if item.get("revision") != read_contact(conn, owner)["revision"]:
            raise ValueError("This record changed. Reload it before saving your edits.")
        write_contact(conn, owner, item)
        return {"item": read_contact(conn, owner)}


def write_contact(conn, owner, item):
    conn.execute("""
        INSERT INTO user_contact_details (user_id, full_name, email, phone, location, website)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (user_id) DO UPDATE SET
            full_name=excluded.full_name, email=excluded.email, phone=excluded.phone,
            location=excluded.location, website=excluded.website
    """, (owner, *(_text(item, key) for key in CONTACT_FIELDS)))


def read_resumes(conn, owner):
    resumes = {row["id"]: {**dict(row), "versions": []} for row in conn.execute("""
        SELECT id, name FROM resumes WHERE user_id = ? ORDER BY name COLLATE NOCASE, id
    """, (owner,))}
    for row in conn.execute("""
        SELECT v.id, v.resume_id, v.version_no, v.target_job_version_id,
               COALESCE(d.profile, 'general') AS profile
        FROM resume_versions v
        LEFT JOIN resume_version_details d
          ON d.user_id = v.user_id AND d.resume_version_id = v.id
        WHERE v.user_id = ? ORDER BY v.resume_id, v.version_no DESC
    """, (owner,)):
        version = dict(row)
        resumes[version.pop("resume_id")]["versions"].append(version)
    return list(resumes.values())


def section_paragraphs(sections):
    for key, label in RESUME_SECTIONS.items():
        content = sections.get(key, "")
        if content:
            if key != "about_me":
                yield "heading", label
            for paragraph in content.splitlines():
                yield "body", paragraph


def composed_paragraphs(sections, composition, *, include_contact=True):
    if include_contact:
        for value in composition["contact"].values():
            if value:
                yield "body", value
    for key in RESUME_SECTIONS:
        if key != "professional_history":
            yield from section_paragraphs({key: sections[key]})
        elif composition["history"]:
            yield "heading", RESUME_SECTIONS[key]
            for block in composition["history"]:
                if "bullet_id" in block:
                    yield "bullet", block["content"]
                else:
                    for line in block["text"].splitlines():
                        yield "body", line


def read_composition(conn, owner, version_id):
    row = conn.execute("""
        SELECT contact_json, history_json FROM resume_version_composition
        WHERE user_id = ? AND resume_version_id = ?
    """, (owner, version_id)).fetchone()
    if row is None:
        return None
    contents = {bullet["id"]: bullet["content"] for bullet in conn.execute("""
        SELECT b.id, b.content FROM resume_version_bullets AS vb
        JOIN resume_bullets AS b ON b.user_id = vb.user_id AND b.id = vb.bullet_id
        WHERE vb.user_id = ? AND vb.resume_version_id = ?
    """, (owner, version_id))}
    history = json.loads(row["history_json"])
    for block in history:
        if "bullet_id" in block:
            block["content"] = contents[block["bullet_id"]]
    return {"contact": json.loads(row["contact_json"]), "history": history}


def _composition(conn, owner, item, previous):
    provided = item.get("composition")
    inherited = previous and previous.get("composition")
    if provided is None:
        if inherited and "professional_history" in item and _text(item, "professional_history") != previous["professional_history"]:
            raise ValueError("Use the structured history to edit this résumé’s text and bullets.")
        return inherited
    if (not isinstance(provided, dict) or not isinstance(provided.get("contact"), dict)
            or not isinstance(provided.get("history"), list)):
        raise ValueError("Provide contact fields and an ordered résumé history.")
    if len(provided["history"]) > 2000:
        raise ValueError("The résumé history has too many entries.")
    contact = {key: _text(provided["contact"], key) for key in CONTACT_FIELDS}
    history = []
    seen = set()
    for block in provided["history"]:
        if not isinstance(block, dict) or ("bullet_id" in block) == ("text" in block):
            raise ValueError("Provide a text block or a saved bullet for each history entry.")
        if "text" in block:
            value = _text(block, "text")
            if value:
                history.append({"text": value})
            continue
        bullet_id = block["bullet_id"]
        if type(bullet_id) is not int or not 0 < bullet_id < 2**63 or bullet_id in seen:
            raise ValueError("Choose a saved bullet only once per résumé.")
        bullet = conn.execute("SELECT content FROM resume_bullets WHERE user_id = ? AND id = ?",
                              (owner, bullet_id)).fetchone()
        if bullet is None:
            raise ValueError("The selected bullet is unavailable.")
        seen.add(bullet_id)
        history.append({"bullet_id": bullet_id, "content": bullet["content"]})
    return {"contact": contact, "history": history}


def _write_composition(conn, owner, version_id, composition):
    history = []
    ordinal = 0
    for block in composition["history"]:
        if "bullet_id" in block:
            bullet_id = block["bullet_id"]
            conn.execute("""
                INSERT INTO resume_version_bullets (user_id, resume_version_id, ordinal, bullet_id)
                VALUES (?, ?, ?, ?)
            """, (owner, version_id, ordinal, bullet_id))
            ordinal += 1
            history.append({"bullet_id": bullet_id})
        else:
            history.append(block)
    conn.execute("""
        INSERT INTO resume_version_composition (user_id, resume_version_id, contact_json, history_json)
        VALUES (?, ?, ?, ?)
    """, (owner, version_id, json.dumps(composition["contact"], ensure_ascii=False),
          json.dumps(history, ensure_ascii=False)))


def _read_version(conn, owner, version_id):
    row = conn.execute("""
        SELECT v.id, v.resume_id, r.name, v.version_no, v.target_job_version_id,
               j.title AS target_job_title, o.name AS target_job_organization, j.version_no AS target_job_revision,
               d.profile, d.about_me, d.summary, d.professional_history, d.educational_history, d.skills
        FROM resume_versions v
        JOIN resumes r ON r.user_id = v.user_id AND r.id = v.resume_id
        LEFT JOIN resume_version_details d ON d.user_id = v.user_id AND d.resume_version_id = v.id
        LEFT JOIN job_posting_versions j ON j.user_id = v.user_id AND j.id = v.target_job_version_id
        LEFT JOIN organizations o ON o.user_id = j.user_id AND o.id = j.organization_id
        WHERE v.user_id = ? AND v.id = ?
    """, (owner, version_id)).fetchone()
    if row is None:
        raise ValueError("Résumé version was not found.")
    item = dict(row)
    composition = read_composition(conn, owner, version_id)
    if composition is not None:
        item["composition"] = composition
    legacy = item["profile"] is None
    item["legacy_text"] = False
    if legacy:
        from .resume_export import _read_version as read_export

        snapshot = read_export(conn, owner, version_id)
        item.update(dict.fromkeys(RESUME_SECTIONS, ""), profile="general")
        if snapshot.intro or snapshot.bullets or snapshot.credentials:
            item["summary"] = snapshot.intro or ""
            item["professional_history"] = "\n".join(snapshot.bullets)
            item["educational_history"] = "\n".join(snapshot.credentials)
        else:
            item["summary"] = snapshot.rendered_text
            item["legacy_text"] = True
    return item


def get_resume_version(path, version_id):
    initialize(path)
    with closing(connect(path)) as conn:
        conn.execute("BEGIN")
        return {"item": _read_version(conn, _owner(conn), version_id)}


def save_resume_version(path, item):
    initialize(path)
    with closing(connect(path)) as conn, immediate_transaction(conn):
        owner = _owner(conn, create=True)
        return {"item": write_resume_version(conn, owner, item)}


def write_resume_version(conn, owner, item):
    resume_id, base_id = item.get("resume_id"), item.get("id")
    creation_token = None
    if resume_id is None:
        name = _text(item, "name")
        if not name:
            raise ValueError("Name is required.")
        creation_token = _text(item, "creation_token")
        if not creation_token or len(creation_token) > 128:
            raise ValueError("A new résumé needs a creation token. Reopen the form and try again.")
        existing = conn.execute("""
            SELECT resume_version_id FROM resume_version_details WHERE user_id = ? AND creation_token = ?
        """, (owner, creation_token)).fetchone()
        if existing:
            return _read_version(conn, owner, existing[0])
        resume_id = conn.execute("""
            INSERT INTO resumes (user_id, name) VALUES (?, ?) RETURNING id
        """, (owner, name)).fetchone()[0]
    if type(resume_id) is not int or (base_id is not None and type(base_id) is not int):
        raise ValueError("Choose a valid résumé version.")
    resume = conn.execute("SELECT name FROM resumes WHERE user_id = ? AND id = ?",
                          (owner, resume_id)).fetchone()
    if resume is None:
        raise ValueError("This record is no longer available in the workspace.")
    latest = conn.execute("""
        SELECT id, version_no FROM resume_versions
        WHERE user_id = ? AND resume_id = ? ORDER BY version_no DESC LIMIT 1
    """, (owner, resume_id)).fetchone()
    if base_id != (latest["id"] if latest else None):
        raise ValueError("This record changed. Reload it before saving your edits.")

    profile = item.get("profile")
    if profile not in RESUME_PROFILES:
        raise ValueError("Select a valid résumé profile.")
    target = item.get("target_job_version_id")
    if profile == "targeted" and target is None:
        raise ValueError("Choose a saved job for the Targeted profile.")
    if target is not None and (type(target) is not int or not conn.execute(
        "SELECT 1 FROM job_posting_versions WHERE user_id = ? AND id = ?", (owner, target),
    ).fetchone()):
        raise ValueError("The selected job is unavailable.")
    sections = {key: _text(item, key) for key in RESUME_SECTIONS}
    previous = _read_version(conn, owner, latest["id"]) if latest else None
    composition = _composition(conn, owner, item, previous)
    if composition is not None:
        sections["professional_history"] = "\n".join(
            "• " + block["content"] if "bullet_id" in block else block["text"]
            for block in composition["history"]
        )
    if previous and (profile == previous["profile"] and target == previous["target_job_version_id"]
                     and composition == previous.get("composition")
                     and sections == {key: previous[key] for key in RESUME_SECTIONS}):
        return previous
    paragraphs = (section_paragraphs(sections) if composition is None
                  else composed_paragraphs(sections, composition, include_contact=False))
    rendered = "\n".join(text for _, text in paragraphs) or resume["name"]
    version_id = conn.execute("""
        INSERT INTO resume_versions (user_id, resume_id, version_no, target_job_version_id, rendered_text)
        VALUES (?, ?, ?, ?, ?) RETURNING id
    """, (owner, resume_id, latest["version_no"] + 1 if latest else 1, target, rendered)).fetchone()[0]
    conn.execute("""
        INSERT INTO resume_version_details (user_id, resume_version_id, profile, about_me, summary,
                                            professional_history, educational_history, skills, creation_token)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (owner, version_id, profile, *sections.values(), creation_token))
    if composition is not None:
        _write_composition(conn, owner, version_id, composition)
    return _read_version(conn, owner, version_id)
