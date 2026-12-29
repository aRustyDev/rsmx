from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from resumx import __main__ as cli
from resumx.migrate import CATCH_UP_INDEXES, MIGRATIONS, PROFILE_KEY, connect, initialize
from resumx.paths import SCHEMA_DIR


def seed_sources(conn):
    conn.executescript("""
        INSERT INTO users (id) VALUES (1), (2);
        INSERT INTO source_documents (id, user_id, kind, content)
            VALUES (1, 1, 'job_posting', 'Example source');
        INSERT INTO job_postings (id, user_id) VALUES (1, 1);
        INSERT INTO job_posting_versions (
            id, user_id, job_posting_id, version_no, source_document_id, extraction_revision, title
        ) VALUES (1, 1, 1, 1, 1, 'fixture', 'Example job');
        INSERT INTO job_criteria (id, user_id, job_posting_version_id, ordinal, kind, content)
            VALUES (1, 1, 1, 0, 'requirement', 'Example criterion');
        INSERT INTO resumes (id, user_id, name) VALUES (1, 2, 'Example résumé');
        INSERT INTO resume_versions (id, user_id, resume_id, version_no, rendered_text)
            VALUES (1, 2, 1, 1, 'Example résumé');
    """)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite3"

    def legacy_database(self, queue=False):
        with closing(connect(self.path)) as conn, conn:
            conn.executescript((SCHEMA_DIR / "schema.sql").read_text(encoding="utf-8"))
            if queue:
                conn.executescript((SCHEMA_DIR / "migrations" / "001_embedding_queue.sql").read_text(encoding="utf-8"))
            seed_sources(conn)

    def test_fresh_and_concurrent_initialization(self):
        with ThreadPoolExecutor(max_workers=4) as workers:
            self.assertEqual(list(workers.map(initialize, [self.path] * 4)).count(True), 1)
        with closing(connect(self.path)) as conn:
            self.assertEqual(
                [tuple(row) for row in conn.execute("SELECT version, name FROM schema_migrations ORDER BY version")],
                list(enumerate(MIGRATIONS)),
            )
            schema_version = conn.execute("PRAGMA schema_version").fetchone()[0]
            self.assertFalse(initialize(self.path))
            self.assertEqual(conn.execute("PRAGMA schema_version").fetchone()[0], schema_version)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_base_upgrade_backfills_and_restores_indexes_and_profile(self):
        self.legacy_database()
        with closing(connect(self.path)) as conn, conn:
            for name in CATCH_UP_INDEXES:
                conn.execute(f"DROP INDEX {name}")
            conn.execute("DELETE FROM embedding_profiles")
        initialize(self.path)
        initialize(self.path)
        with closing(connect(self.path)) as conn:
            queue = conn.execute(
                "SELECT user_id, job_criterion_id, resume_version_id FROM embedding_queue ORDER BY id"
            )
            self.assertEqual([tuple(row) for row in queue], [(1, 1, None), (2, None, 1)])
            names = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='index'")}
            self.assertTrue(set(CATCH_UP_INDEXES) <= names)
            self.assertEqual(conn.execute("SELECT profile_key FROM embedding_profiles").fetchone()[0], PROFILE_KEY)
            self.assertEqual(conn.execute("SELECT content FROM source_documents WHERE id=1").fetchone()[0], "Example source")

    def test_legacy_queue_keeps_ids_and_high_water_mark(self):
        self.legacy_database(queue=True)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM embedding_queue WHERE resume_version_id=1")
            conn.execute("INSERT INTO embedding_queue (id,user_id,resume_version_id) VALUES (500,2,1)")
            conn.execute("DELETE FROM embedding_queue WHERE id=500")
            conn.execute("""
                INSERT INTO match_runs (
                    id,user_id,job_posting_version_id,embedding_profile_id,scoring_revision,as_of_date,input_sha256
                ) SELECT 8,1,1,id,'legacy','2026-12-01',zeroblob(32) FROM embedding_profiles
            """)
            conn.execute("""
                INSERT INTO criterion_matches (
                    user_id,match_run_id,job_posting_version_id,criterion_id,status
                ) VALUES(1,8,1,1,'unknown')
            """)
        with ThreadPoolExecutor(max_workers=2) as workers:
            list(workers.map(initialize, [self.path] * 2))
        with closing(connect(self.path)) as conn, conn:
            self.assertEqual([row[0] for row in conn.execute("SELECT id FROM embedding_queue")], [1])
            self.assertEqual(conn.execute("SELECT status FROM criterion_matches WHERE match_run_id=8").fetchone()[0], "unknown")
            self.assertEqual(conn.execute("SELECT count(*) FROM match_run_snapshots").fetchone()[0], 0)
            conn.execute("UPDATE job_criteria SET content='Edited criterion' WHERE id=1")
            self.assertEqual(conn.execute("SELECT id FROM embedding_queue").fetchone()[0], 501)
            conn.execute("DELETE FROM job_criteria WHERE id=1")
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_queue").fetchone()[0], 0)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_wrong_owner_or_target_is_rejected_and_upgrade_rolls_back(self):
        self.legacy_database(queue=True)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("UPDATE embedding_queue SET user_id=2 WHERE job_criterion_id=1")
        with self.assertRaisesRegex(RuntimeError, "job IDs 1"):
            initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_schema WHERE name='schema_migrations'").fetchone())
            self.assertEqual(conn.execute("SELECT user_id FROM embedding_queue WHERE id=1").fetchone()[0], 2)
            conn.execute("UPDATE embedding_queue SET user_id=1 WHERE id=1")
        initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE embedding_queue SET user_id=2 WHERE job_criterion_id=1")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE embedding_queue SET user_id=1 WHERE resume_version_id=1")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO embedding_queue (user_id, job_criterion_id) VALUES (2,1)")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO embedding_queue (user_id, resume_version_id) VALUES (1,1)")

    def test_conflicting_catch_up_rolls_back_queue_rebuild(self):
        self.legacy_database(queue=True)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("DROP INDEX job_posting_versions_by_source")
            conn.execute("CREATE INDEX job_posting_versions_by_source ON job_posting_versions(source_document_id)")
        with self.assertRaisesRegex(RuntimeError, "job_posting_versions_by_source conflicts"):
            initialize(self.path)
        with closing(connect(self.path)) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_schema WHERE name='schema_migrations'").fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_schema WHERE name='embedding_inputs_by_job_criterion'").fetchone())
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_queue").fetchone()[0], 2)

    def test_reject_unrelated_or_newer_databases(self):
        with closing(connect(self.path)) as conn, conn:
            conn.execute("CREATE TABLE other (id INTEGER PRIMARY KEY)")
        with self.assertRaisesRegex(RuntimeError, "supported rsmx schema"):
            initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("DROP TABLE other")
            conn.execute("PRAGMA user_version = 999")
        with self.assertRaisesRegex(RuntimeError, "Unsupported schema version"):
            initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("PRAGMA user_version = 0")
        initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO schema_migrations (version,name) VALUES(999,'future')")
        with self.assertRaisesRegex(RuntimeError, "Unsupported schema migration history"):
            initialize(self.path)

    def test_edit_during_embedding_drops_stale_work(self):
        initialize(self.path)
        with closing(connect(self.path)) as conn, conn:
            seed_sources(conn)
            conn.execute("DELETE FROM embedding_queue WHERE resume_version_id=1")
            digest = conn.execute(
                "SELECT model_revision FROM embedding_profiles WHERE profile_key=?", (PROFILE_KEY,)
            ).fetchone()[0]

        embedding = b"\x00\x00\x80\x3f" + bytes(3068)

        def embed_while_editing(text, model):
            with closing(connect(self.path)) as conn, conn:
                conn.execute("UPDATE job_criteria SET content='Fresh text' WHERE id=1")
            return embedding

        with patch.object(cli, "model_revision", return_value=digest), patch.object(cli, "embed", embed_while_editing):
            self.assertEqual(cli.process_pending(self.path), 0)
        with closing(connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_inputs").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT job_criterion_id FROM embedding_queue").fetchone()[0], 1)

        with patch.object(cli, "model_revision", return_value=digest), patch.object(cli, "embed", return_value=embedding):
            self.assertEqual(cli.process_pending(self.path), 1)
        with closing(connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT embedding FROM embedding_vectors_768").fetchone()[0], embedding)
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_queue").fetchone()[0], 0)
