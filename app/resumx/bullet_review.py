"""Read imported résumé bullets and confirm links to career evidence."""

from contextlib import closing
import json

from .intake import I, S, _owner, obj, write_confirmed_experience
from .migrate import connect, immediate_transaction, initialize
from .worker import start_worker


ID = {**I, "maximum": 2**63 - 1}
BULLET_READ_SCHEMA = obj({"bullet_id": ID}, ("bullet_id",))
BULLET_REVIEW_SCHEMA = {
    **obj({
        "bullet_id": ID,
        "request_id": {**S, "maxLength": 128},
        "confirmed": {"type": "boolean"},
        "experience_ids": {"type": "array", "items": ID, "minItems": 1, "maxItems": 100, "uniqueItems": True},
        "new_experience": obj({
            "origin_id": ID,
            "kind": {"enum": ["activity", "achievement", "project"]},
            "content": {**S, "maxLength": 20000},
            "position_id": ID,
        }, ("origin_id", "kind", "content")),
    }, ("bullet_id", "request_id", "confirmed")),
    "anyOf": [{"required": ["experience_ids"]}, {"required": ["new_experience"]}],
}


def read_bullets(conn, owner):
    return [dict(row) for row in conn.execute("""
        SELECT b.id, b.content, count(e.id) AS linked_count
        FROM resume_bullets AS b
        LEFT JOIN resume_bullet_sources AS s ON s.user_id = b.user_id AND s.bullet_id = b.id
        LEFT JOIN experience_items AS e
          ON e.user_id = s.user_id AND e.id = s.experience_id AND e.confirmed_at IS NOT NULL
        WHERE b.user_id = ? GROUP BY b.id ORDER BY linked_count = 0 DESC, b.id DESC
    """, (owner,))]


def _origins(conn, owner, bullet_id):
    return [dict(row) for row in conn.execute("""
        SELECT o.id, i.filename, i.resume_version_id, i.source_document_id, o.ordinal,
               o.section, o.context, o.role, o.organization, o.dates, o.source_start, o.source_end,
               substr(d.content, o.source_start + 1, o.source_end - o.source_start) AS source_quote
        FROM resume_import_bullet_origins AS o
        JOIN resume_imports AS i ON i.user_id = o.user_id AND i.id = o.import_id
        JOIN source_documents AS d ON d.user_id = i.user_id AND d.id = i.source_document_id
        WHERE o.user_id = ? AND o.bullet_id = ? ORDER BY i.id, o.ordinal
    """, (owner, bullet_id))]


def _read_bullet(conn, owner, bullet_id):
    bullet = conn.execute("""
        SELECT id, content, perspective FROM resume_bullets WHERE user_id = ? AND id = ?
    """, (owner, bullet_id)).fetchone()
    if bullet is None:
        raise ValueError("Résumé bullet was not found.")
    experiences = [dict(row) for row in conn.execute("""
        SELECT e.id, e.content, e.kind, e.position_id
        FROM resume_bullet_sources AS s
        JOIN experience_items AS e ON e.user_id = s.user_id AND e.id = s.experience_id
        WHERE s.user_id = ? AND s.bullet_id = ? AND e.confirmed_at IS NOT NULL ORDER BY e.id
    """, (owner, bullet_id))]
    return {**dict(bullet), "origins": _origins(conn, owner, bullet_id), "experiences": experiences,
            "linked_count": len(experiences)}


def get_resume_bullet(path, bullet_id):
    initialize(path)
    with closing(connect(path)) as conn:
        conn.execute("BEGIN")
        return {"item": _read_bullet(conn, _owner(conn), bullet_id)}


def _create_experience(conn, owner, bullet, item):
    origin = next((source for source in bullet["origins"] if source["id"] == item["origin_id"]), None)
    if origin is None:
        raise ValueError("Choose a source excerpt for this bullet.")
    content = item["content"].strip()
    if not content or "\0" in content:
        raise ValueError("Enter a description of what you did.")
    position = item.get("position_id")
    existing = conn.execute("""
        SELECT id FROM experience_items WHERE user_id = ? AND position_id IS ? AND kind = ?
            AND content = ? AND source_document_id = ? AND source_start = ? AND source_end = ?
            AND confirmed_at IS NOT NULL ORDER BY id LIMIT 1
    """, (owner, position, item["kind"], content, origin["source_document_id"],
          origin["source_start"], origin["source_end"])).fetchone()
    if existing:
        return existing["id"], False
    experience_id = write_confirmed_experience(conn, owner, position, {
        **item, "content": content, "source_start": origin["source_start"], "source_end": origin["source_end"],
    }, origin["source_document_id"])
    return experience_id, True


def _confirm_review(conn, owner, args):
    if owner is None:
        raise ValueError("Résumé bullet was not found.")
    receipt_id = "resume-bullet-review/" + args["request_id"]
    receipt = conn.execute("""
        SELECT kind, user_id, result_json FROM intake_receipts WHERE draft_id = ?
    """, (receipt_id,)).fetchone()
    bullet_id = args["bullet_id"]
    if receipt:
        existing = json.loads(receipt["result_json"])
        if receipt["kind"] != "resume_bullet_review" or receipt["user_id"] != owner or existing["bullet_id"] != bullet_id:
            raise ValueError("The review request belongs to another record.")
        return existing, False

    experience_ids = list(args.get("experience_ids", ()))
    for experience_id in experience_ids:
        if not conn.execute("""
            SELECT 1 FROM experience_items WHERE user_id = ? AND id = ? AND confirmed_at IS NOT NULL
        """, (owner, experience_id)).fetchone():
            raise ValueError("Choose confirmed Experience entries from this workspace.")

    bullet = _read_bullet(conn, owner, bullet_id)
    created_id = None
    if "new_experience" in args:
        experience_id, created = _create_experience(conn, owner, bullet, args["new_experience"])
        if experience_id not in experience_ids:
            experience_ids.append(experience_id)
        if created:
            created_id = experience_id
    if not experience_ids:
        raise ValueError("Choose an Experience entry or create one before confirming.")
    conn.executemany("""
        INSERT INTO resume_bullet_sources (user_id, bullet_id, experience_id) VALUES (?, ?, ?)
        ON CONFLICT (user_id, bullet_id, experience_id) DO NOTHING
    """, ((owner, bullet_id, experience_id) for experience_id in experience_ids))
    result = {"bullet_id": bullet_id, "experience_ids": experience_ids, "created_experience_id": created_id}
    conn.execute("""
        INSERT INTO intake_receipts (draft_id, user_id, kind, result_json)
        VALUES (?, ?, 'resume_bullet_review', ?)
    """, (receipt_id, owner, json.dumps(result)))
    return result, created_id is not None


def review_resume_bullet(path, args):
    if args.get("confirmed") is not True:
        raise ValueError("Confirm the Experience links before saving.")
    initialize(path)
    with closing(connect(path)) as conn, immediate_transaction(conn):
        owner = _owner(conn)
        receipt, created = _confirm_review(conn, owner, args)
        result = {**receipt, "item": _read_bullet(conn, owner, args["bullet_id"])}
    if created:
        try:
            start_worker(path)
        except OSError:
            result["indexing_warning"] = "Experience was saved. The indexing worker could not start."
    return result
