"""Install the base schema and apply rsmx migrations once per database."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3


from .paths import SCHEMA_DIR


PROFILE_KEY = "embeddinggemma-2-text-768-v1"
MIGRATIONS = (
    "000_base",
    "001_embedding_queue",
    "002_embedding_queue_ownership",
    "003_baseline_catch_up",
    "004_match_run_snapshots",
    "005_experience_queue",
    "006_resume_editor",
    "007_resume_import",
)
CATCH_UP_INDEXES = (
    "job_posting_versions_by_source",
    "criterion_match_evidence_by_experience",
    "criterion_match_evidence_by_credential",
)


def connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def immediate_transaction(conn):
    """Own a SQLite write transaction, including on an autocommit connection."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _execute_sql(conn, source):
    # All bundled files put at most one complete statement on each line.
    # A trigger body can span several lines and contain internal semicolons.
    statement = ""
    for line in source.splitlines(keepends=True):
        if not statement and (not line.strip() or line.lstrip().startswith("--")):
            continue
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    if statement.strip():
        raise RuntimeError("Incomplete statement in migration SQL.")


def _migration_sql(version):
    return (SCHEMA_DIR / "migrations" / f"{MIGRATIONS[version]}.sql").read_text(encoding="utf-8")


def _base_sql():
    source = (SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8")
    # The standalone schema has its own transaction and connection pragma.
    return source.split("\nBEGIN;\n", 1)[1].rsplit("\nCOMMIT;", 1)[0]


def _schema_objects(conn):
    return {
        (kind, name): " ".join(sql.split())
        for kind, name, sql in conn.execute("""
            SELECT type, name, sql FROM sqlite_schema
            WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'
        """)
    }


def _legacy_version(conn, reference):
    if conn.execute("PRAGMA user_version").fetchone()[0] != 0:
        raise RuntimeError("Unsupported schema version for an untracked rsmx database.")
    actual = _schema_objects(conn)
    if not actual:
        return -1

    has_queue = ("table", "embedding_queue") in actual
    if has_queue:
        _execute_sql(reference, _migration_sql(1))
    expected = _schema_objects(reference)
    expected_objects = {
        key for key in expected if key[0] != "index" or key[1] not in CATCH_UP_INDEXES
    }
    actual_structure = {key for key in actual if key[0] != "index"}
    expected_structure = {key for key in expected if key[0] != "index"}
    if actual_structure != expected_structure or any(
        actual.get(key) != expected[key] for key in expected_objects
    ):
        raise RuntimeError("Database does not match a supported rsmx schema. Use a compatible database or a backup.")
    return int(has_queue)


def _check_queue_ownership(conn):
    invalid_ids = [
        str(row[0])
        for row in conn.execute("""
            SELECT q.id
            FROM embedding_queue AS q
            LEFT JOIN job_criteria AS j ON j.id = q.job_criterion_id AND j.user_id = q.user_id
            LEFT JOIN resume_versions AS r ON r.id = q.resume_version_id AND r.user_id = q.user_id
            WHERE (q.job_criterion_id IS NOT NULL AND j.id IS NULL)
               OR (q.resume_version_id IS NOT NULL AND r.id IS NULL)
            ORDER BY q.id
        """)
    ]
    if invalid_ids:
        raise RuntimeError(
            "Embedding queue contains missing or wrong-owner targets for job IDs "
            + ", ".join(invalid_ids)
            + ". Repair these queue rows before retrying the upgrade."
        )


def _check_catch_up(conn, reference):
    actual = _schema_objects(conn)
    expected = _schema_objects(reference)
    for name in CATCH_UP_INDEXES:
        key = ("index", name)
        if actual.get(key) != expected[key]:
            raise RuntimeError(f"The existing index {name} conflicts with the rsmx definition.")

    query = """
        SELECT model_name, model_revision, dimensions, query_template, document_template, recipe_revision
        FROM embedding_profiles WHERE profile_key = ?
    """
    actual_profile = conn.execute(query, (PROFILE_KEY,)).fetchone()
    expected_profile = reference.execute(query, (PROFILE_KEY,)).fetchone()
    if actual_profile is None or expected_profile is None or tuple(actual_profile) != tuple(expected_profile):
        raise RuntimeError(f"The existing profile {PROFILE_KEY} differs from the rsmx definition.")


def _upgrade(conn, adopted):
    for version, name in enumerate(MIGRATIONS):
        if version <= adopted:
            continue
        if version == 2:
            _check_queue_ownership(conn)
        _execute_sql(conn, _base_sql() if version == 0 else _migration_sql(version))
        if version == 1:
            conn.execute("""
                INSERT INTO embedding_queue (user_id, job_criterion_id)
                SELECT user_id, id FROM job_criteria ORDER BY id
            """)
            conn.execute("""
                INSERT INTO embedding_queue (user_id, resume_version_id)
                SELECT user_id, id FROM resume_versions ORDER BY id
            """)
        conn.execute("INSERT INTO schema_migrations (version, name) VALUES (?, ?)", (version, name))


def _apply_pending(conn):
    objects = _schema_objects(conn)
    if ("table", "schema_migrations") in objects:
        applied = [
            tuple(row)
            for row in conn.execute("SELECT version, name FROM schema_migrations ORDER BY version")
        ]
        if not applied or applied != list(enumerate(MIGRATIONS[:len(applied)])):
            raise RuntimeError("Unsupported schema migration history. Use a compatible rsmx version or a backup.")
        adopted = len(applied) - 1
        if adopted == len(MIGRATIONS) - 1:
            return False
    else:
        with closing(sqlite3.connect(":memory:")) as reference:
            _execute_sql(reference, _base_sql())
            adopted = _legacy_version(conn, reference)
        conn.execute("""
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY CHECK (version >= 0),
                name TEXT NOT NULL UNIQUE,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) STRICT
        """)
        conn.executemany(
            "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
            enumerate(MIGRATIONS[:adopted + 1]),
        )

    _upgrade(conn, adopted)
    if adopted < 3:
        with closing(sqlite3.connect(":memory:")) as reference:
            _execute_sql(reference, _base_sql())
            _check_catch_up(conn, reference)
    violation = conn.execute("PRAGMA foreign_key_check").fetchone()
    if violation is not None:
        raise RuntimeError(f"Foreign-key violation in {violation[0]}; the upgrade was rolled back.")
    return True


def initialize(path) -> bool:
    """Upgrade under one write lock and report whether migrations committed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn:
        with immediate_transaction(conn):
            upgraded = _apply_pending(conn)
        if upgraded:
            conn.execute("PRAGMA optimize")
    return upgraded
