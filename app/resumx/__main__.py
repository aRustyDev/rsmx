"""Commands for setting up and checking the local rsmx workspace."""

import argparse
from contextlib import closing
import hashlib
from http.client import HTTPConnection, HTTPException
import importlib.resources
import json
import math
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import uuid

from .match_replay import normalize_vector, rank_experiences
from .migrate import PROFILE_KEY, connect, immediate_transaction, initialize
from .paths import DIAGRAMS_DIR, workspace_database


DATABASE = workspace_database()


def ollama_request(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    try:
        # Connect directly to loopback without following redirects or using proxy settings.
        with closing(HTTPConnection("127.0.0.1", 11434, timeout=180)) as connection:
            connection.request("GET" if data is None else "POST", path, body=data,
                               headers={"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    detail = f"HTTP {response.status} {response.reason}"
                    try:
                        error = json.load(response)
                        if isinstance(error, dict):
                            detail = error.get("error", detail)
                    except ValueError:
                        pass
                    raise RuntimeError(f"Ollama reported: {detail}")
                return json.load(response)
    except (HTTPException, OSError) as error:
        raise RuntimeError(f"Cannot use Ollama ({error}). Open Ollama and check that it is running.") from error


def model_revision(model_name):
    models = ollama_request("/api/tags").get("models", [])
    for model in models:
        if model.get("name") == model_name:
            return model["digest"]
    raise RuntimeError(f"Model {model_name} is missing. Run 'ollama pull {model_name}'.")


def embed(text, model_name):
    response = ollama_request("/api/embed", {"model": model_name, "input": text, "truncate": False})
    vectors = response.get("embeddings", [])
    if len(vectors) != 1 or len(vectors[0]) != 768:
        raise RuntimeError("Ollama returned an embedding with an unexpected size.")
    vector = vectors[0]
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector):
        raise RuntimeError("Ollama returned an invalid embedding.")
    length = math.sqrt(sum(value * value for value in vector))
    if not math.isfinite(length) or length == 0:
        raise RuntimeError("Ollama returned a zero or invalid embedding.")
    return struct.pack("<768f", *(value / length for value in vector))


def _default_profile(conn):
    profile = conn.execute("SELECT * FROM embedding_profiles WHERE profile_key = ?", (PROFILE_KEY,)).fetchone()
    if profile is None:
        raise RuntimeError("Default embedding profile is missing. Run the init command.")
    if profile["dimensions"] != 768:
        raise RuntimeError("The default embedding profile must use 768 dimensions.")
    if model_revision(profile["model_name"]) != profile["model_revision"]:
        raise RuntimeError(
            f"Ollama model {profile['model_name']} has a different digest from the default profile. "
            "Check the model version before generating embeddings."
        )
    return profile


def _encode_text(profile, role, content):
    rendered = profile[f"{role}_template"].format(text=content)
    vector = embed(rendered, profile["model_name"])
    if model_revision(profile["model_name"]) != profile["model_revision"]:
        raise RuntimeError("The Ollama model changed during embedding. Run the embedding command again.")
    return hashlib.sha256(rendered.encode("utf-8")).digest(), vector


def _cache_embedding(conn, profile_id, user_id, role, digest, vector, *,
                     job_criterion_id=None, resume_version_id=None, experience_id=None):
    input_id = conn.execute("""
        INSERT INTO embedding_inputs
        (user_id, profile_id, dimensions, encoding_role, input_sha256,
         job_criterion_id, resume_version_id, experience_id)
        VALUES (?, ?, 768, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, profile_id, encoding_role, target_kind, target_id)
        DO UPDATE SET input_sha256 = excluded.input_sha256
        RETURNING id
    """, (user_id, profile_id, role, digest, job_criterion_id, resume_version_id, experience_id)).fetchone()[0]
    conn.execute("""
        INSERT INTO embedding_vectors_768(input_id, embedding) VALUES (?, ?)
        ON CONFLICT(input_id) DO UPDATE SET embedding = excluded.embedding
    """, (input_id, vector))


def process_pending(path, *, job_version_id=None):
    with closing(connect(path)) as conn:
        jobs = conn.execute("""
            SELECT q.id, q.user_id, q.job_criterion_id, q.resume_version_id, q.experience_id,
                   COALESCE(j.content, r.rendered_text, e.content) AS content
            FROM embedding_queue q
            LEFT JOIN job_criteria j ON j.id = q.job_criterion_id AND j.user_id = q.user_id
            LEFT JOIN resume_versions r ON r.id = q.resume_version_id AND r.user_id = q.user_id
            LEFT JOIN experience_items e ON e.id = q.experience_id AND e.user_id = q.user_id
            WHERE (? IS NULL OR j.job_posting_version_id = ?)
            ORDER BY q.id
        """, (job_version_id, job_version_id)).fetchall()
        completed = 0
        for job in jobs:
            token = uuid.uuid4().hex
            with immediate_transaction(conn):
                claimed = conn.execute("""
                    UPDATE embedding_queue SET claim_token = ?, claimed_until = unixepoch() + 600,
                        last_error = NULL
                    WHERE id = ? AND (claim_token IS NULL OR claimed_until < unixepoch())
                """, (token, job["id"])).rowcount
            if not claimed:
                continue
            role = "query" if job["job_criterion_id"] is not None else "document"
            try:
                profile = _default_profile(conn)
                digest, vector = _encode_text(profile, role, job["content"])
            except Exception:
                with immediate_transaction(conn):
                    conn.execute("""
                        UPDATE embedding_queue SET claim_token = NULL, claimed_until = NULL,
                            last_error = 'Embedding failed. Check the local model and retry.'
                        WHERE id = ? AND claim_token = ?
                    """, (job["id"], token))
                raise
            with immediate_transaction(conn):
                # A trigger replaces the queue row when source text changes.
                if conn.execute("""
                    SELECT 1 FROM embedding_queue
                    WHERE id = ? AND user_id = ?
                      AND job_criterion_id IS ? AND resume_version_id IS ? AND experience_id IS ?
                      AND claim_token = ?
                """, (job["id"], job["user_id"], job["job_criterion_id"], job["resume_version_id"], job["experience_id"], token)).fetchone() is None:
                    continue
                _cache_embedding(
                    conn, profile["id"], job["user_id"], role, digest, vector,
                    job_criterion_id=job["job_criterion_id"], resume_version_id=job["resume_version_id"],
                    experience_id=job["experience_id"],
                )
                conn.execute("DELETE FROM embedding_queue WHERE id = ? AND user_id = ?", (job["id"], job["user_id"]))
                completed += 1
    return completed


def load_vector(conn):
    try:
        extension = importlib.resources.files("sqlite_vector.binaries") / "vector"
        conn.enable_load_extension(True)
        try:
            conn.load_extension(str(extension))
        finally:
            conn.enable_load_extension(False)
        conn.execute("SELECT vector_init('embedding_vectors_768', 'embedding', 'type=FLOAT32,dimension=768,distance=COSINE')")
    except (ImportError, AttributeError, sqlite3.Error) as error:
        raise RuntimeError(f"Could not load SQLite Vector ({error}). Run 'uv sync --locked --managed-python'.") from error


def _seed_demo_job(conn, job_title, criterion):
    conn.execute("INSERT INTO users(id) VALUES (1)")
    conn.execute(
        "INSERT INTO source_documents(id,user_id,kind,content) VALUES (1,1,'job_posting',?)",
        (f"{job_title} role",),
    )
    conn.execute("INSERT INTO job_postings(id,user_id) VALUES (1,1)")
    conn.execute("""
        INSERT INTO job_posting_versions
        (id,user_id,job_posting_id,version_no,source_document_id,extraction_revision,title)
        VALUES (1,1,1,1,1,'demo',?)
    """, (job_title,))
    conn.execute("""
        INSERT INTO job_criteria(id,user_id,job_posting_version_id,ordinal,kind,content)
        VALUES (1,1,1,0,'requirement',?)
    """, (criterion,))


def demo_match_report(on_progress=None):
    """Rank the fictional demo résumés using disposable SQLite and local Ollama."""
    job_title = "Data analyst"
    criterion = "Analyze sales data using Python and SQL"
    with tempfile.TemporaryDirectory(prefix="resumx-demo-") as folder:
        path = Path(folder) / "demo.sqlite3"
        initialize(path)
        with closing(connect(path)) as conn, conn:
            _seed_demo_job(conn, job_title, criterion)
            for resume_id, name, content in [
                (1, "Data analyst", "Analyzed sales data and built reports using Python and SQL."),
                (2, "Chef", "Prepared meals and managed a restaurant kitchen."),
            ]:
                conn.execute("INSERT INTO resumes(id,user_id,name) VALUES (?,1,?)", (resume_id, name))
                conn.execute("INSERT INTO resume_versions(id,user_id,resume_id,version_no,rendered_text) VALUES (?,1,?,1,?)", (resume_id, resume_id, content))
            if on_progress:
                on_progress(f"Queued {conn.execute('SELECT count(*) FROM embedding_queue').fetchone()[0]} example records.")
        generated = process_pending(path)
        if on_progress:
            on_progress(f"Generated {generated} local embeddings.")
        with closing(connect(path)) as conn:
            load_vector(conn)
            query = conn.execute("""
                SELECT v.embedding FROM embedding_vectors_768 v JOIN embedding_inputs i ON i.id=v.input_id
                JOIN embedding_profiles p ON p.id=i.profile_id
                WHERE i.job_criterion_id=1 AND i.encoding_role='query' AND p.profile_key=?
            """, (PROFILE_KEY,)).fetchone()[0]
            results = conn.execute("""
                SELECT r.name, rv.rendered_text AS evidence, scan.distance
                FROM vector_full_scan('embedding_vectors_768','embedding',?) scan
                JOIN embedding_inputs i ON i.id=scan.rowid
                JOIN resume_versions rv ON rv.id=i.resume_version_id
                JOIN resumes r ON r.id=rv.resume_id
                JOIN embedding_profiles p ON p.id=i.profile_id
                WHERE i.user_id=1 AND i.encoding_role='document' AND p.profile_key=?
                ORDER BY scan.distance, r.id
            """, (query, PROFILE_KEY)).fetchall()
            if len(results) != 2 or results[0]["name"] != "Data analyst":
                raise RuntimeError("Demo ranking did not match the expected example.")
            return {
                "job_title": job_title,
                "criterion": criterion,
                "fictional": True,
                "candidates": [dict(row) for row in results],
            }


def demo():
    report = demo_match_report(on_progress=print)
    for row in report["candidates"]:
        print(f"{row['name']}: cosine distance {row['distance']:.4f}")
    print("Demo passed. Example data was removed.")


def demo_experience_report():
    """Rank fictional experience entries using disposable SQLite and local Ollama."""
    job_title = "Data analyst"
    criterion = "Analyze sales data using Python and SQL."
    experiences = (
        ("activity", "Trained new kitchen staff in food prep and inventory rotation."),
        ("project", "Built a Python and SQL pipeline to analyze sales data and explain revenue trends."),
        ("achievement", "Summarized weekly sales figures in spreadsheets for regional managers."),
    )
    with tempfile.TemporaryDirectory(prefix="resumx-demo-experience-") as folder:
        path = Path(folder) / "demo.sqlite3"
        initialize(path)
        with closing(connect(path)) as conn, conn:
            _seed_demo_job(conn, job_title, criterion)
            conn.executemany("INSERT INTO experience_items(user_id,kind,content) VALUES (1,?,?)", experiences)
        process_pending(path)

        with closing(connect(path)) as conn:
            profile = _default_profile(conn)
            for item in conn.execute("SELECT id, content FROM experience_items WHERE user_id = 1 ORDER BY id").fetchall():
                digest, vector = _encode_text(profile, "document", item["content"])
                with conn:
                    _cache_embedding(conn, profile["id"], 1, "document", digest, vector, experience_id=item["id"])

            query = conn.execute("""
                SELECT v.embedding
                FROM embedding_inputs AS i
                JOIN embedding_vectors_768 AS v ON v.input_id = i.id
                WHERE i.user_id = 1 AND i.profile_id = ?
                  AND i.encoding_role = 'query' AND i.target_kind = 'job_criterion' AND i.target_id = 1
            """, (profile["id"],)).fetchone()
            candidates = conn.execute("""
                SELECT i.target_id AS experience_id, e.content, v.embedding
                FROM embedding_inputs AS i
                JOIN embedding_vectors_768 AS v ON v.input_id = i.id
                JOIN experience_items AS e ON e.user_id = i.user_id AND e.id = i.target_id
                WHERE i.user_id = 1 AND i.profile_id = ?
                  AND i.encoding_role = 'document' AND i.target_kind = 'experience_item'
            """, (profile["id"],)).fetchall()
            if query is None or len(candidates) != len(experiences):
                raise RuntimeError("The demo did not generate every expected embedding.")

        unpack = struct.Struct(f"<{profile['dimensions']}f").unpack
        ranked = rank_experiences(
            normalize_vector(unpack(query["embedding"])),
            {row["experience_id"]: normalize_vector(unpack(row["embedding"])) for row in candidates},
        )

    evidence = {row["experience_id"]: row["content"] for row in candidates}
    return {
        "job_title": job_title,
        "criterion": criterion,
        "profile_key": profile["profile_key"],
        "dimensions": profile["dimensions"],
        "fictional": True,
        "experiences": [
            {"experience_id": hit.experience_id, "content": evidence[hit.experience_id], "distance": hit.distance}
            for hit in ranked
        ],
    }


def demo_experience():
    report = demo_experience_report()
    print(f"Profile: {report['profile_key']} ({report['dimensions']} dimensions)")
    print(f"Criterion: {report['criterion']}")
    print("Exact cosine distance (lower is closer):")
    for position, experience in enumerate(report["experiences"], start=1):
        print(f"{position}. {experience['distance']:.6f}  {experience['content']}")


def main():
    parser = argparse.ArgumentParser(description="Set up and check the rsmx workspace")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("init", "Initialize or upgrade the workspace database"),
        ("embed-pending", "Index pending records"),
        ("demo", "Show the fictional résumé match"),
        ("demo-experience", "Show the fictional experience ranking"),
        ("plugin-mcp", "Start the MCP server for the configured plugin workspace"),
    ):
        commands.add_parser(name, help=help_text)
    setup_parser = commands.add_parser("setup", help="Configure the workspace shared by both plugins")
    setup_options = setup_parser.add_mutually_exclusive_group()
    setup_options.add_argument("--workspace", type=Path, help="Select an existing or empty workspace folder")
    setup_options.add_argument("--status", action="store_true", help="Show the configured workspace and database")
    setup_options.add_argument("--mcp-config", action="store_true", help="Print a stdio server entry using the absolute uv path")
    args = parser.parse_args()
    try:
        if args.command == "setup":
            from .plugin_workspace import setup

            setup(args, lambda: {
                model["name"]: model["digest"] for model in ollama_request("/api/tags").get("models", [])
            })
        elif args.command == "plugin-mcp":
            from .plugin_workspace import launch

            return launch()
        elif args.command == "demo":
            demo()
        elif args.command == "demo-experience":
            demo_experience()
        else:
            upgraded = initialize(DATABASE)
            if args.command == "init":
                if upgraded:
                    try:
                        from scripts.generate_er_diagrams import generate

                        generate(DATABASE, DIAGRAMS_DIR)
                    except (ImportError, OSError, RuntimeError, sqlite3.Error, ValueError) as error:
                        raise RuntimeError(
                            f"Database migrations committed. ER diagram regeneration failed ({error}). "
                            "Retry with python scripts/generate_er_diagrams.py."
                        ) from error
                    print(f"ER diagrams regenerated in {DIAGRAMS_DIR}")
                print(f"Database ready at {DATABASE}")
            else:
                print(f"Generated {process_pending(DATABASE)} embeddings.")
    except (RuntimeError, sqlite3.Error, OSError, ValueError) as error:
        print(f"rsmx: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
