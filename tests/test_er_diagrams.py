from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from resumx import __main__ as cli
from resumx.migrate import MIGRATIONS, connect, initialize
from scripts.er_schema import anchor, read_schema
from scripts.generate_er_diagrams import generate


class DiagramTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database = self.root / "migrated.sqlite3"
        self.output = self.root / "docs"
        initialize(self.database)

    def test_regenerate_all_views_and_keep_database_read_only(self):
        with closing(connect(self.database)) as connection, connection:
            connection.executescript("""
                INSERT INTO users (id) VALUES (1);
                INSERT INTO source_documents (user_id, kind, content)
                VALUES (1, 'job_posting', 'Fictional applicant content that is not diagram metadata');
            """)
        backup = self.database.read_bytes()
        tables, fks, _ = read_schema(self.database)
        self.assertEqual(generate(self.database, self.output),
                         (len(tables), len(fks), sum(len(table.indexes) for table in tables.values())))
        pages = {path.name: path.read_text() for path in self.output.glob("*.html")}
        self.assertEqual(len(pages), 9)
        hub = pages.pop("rsmx-er.html")
        self.assertEqual(len(re.findall(r' data-entity="', hub)), len(tables))
        self.assertEqual(len(re.findall(r' data-fk="', hub)), len(fks))
        self.assertIn('data-action="fit"', hub)
        self.assertIn("ResizeObserver", hub)
        self.assertIn('id="keys-embedding_queue"', pages["rsmx-er-embeddings.html"])
        self.assertIn('id="keys-match_run_snapshots"', pages["rsmx-er-matches.html"])
        self.assertIn('id="keys-schema_migrations"', pages["rsmx-er-ownership.html"])
        for detail in pages.values():
            self.assertIn('href="rsmx-er.html"', detail)
            self.assertNotIn("Fictional applicant content", detail)
        self.assertEqual(self.database.read_bytes(), backup)
        outputs = {path.name: path.read_bytes() for path in self.output.glob("*.html")}
        generate(self.database, self.output)
        self.assertEqual({path.name: path.read_bytes() for path in self.output.glob("*.html")}, outputs)

    def test_future_tables_columns_and_indexes_appear_automatically(self):
        with closing(connect(self.database)) as connection, connection:
            connection.executescript("""
                ALTER TABLE embedding_queue ADD COLUMN future_attempts INTEGER NOT NULL DEFAULT 0;
                CREATE TABLE "Review Escalations" (
                    id INTEGER PRIMARY KEY,
                    label TEXT NOT NULL,
                    previous_id INTEGER REFERENCES "Review Escalations",
                    job_criterion_id INTEGER NOT NULL REFERENCES job_criteria,
                    alternate_id INTEGER REFERENCES JOB_CRITERIA(ID)
                ) STRICT;
                CREATE UNIQUE INDEX "review label filter"
                    ON "Review Escalations" (lower(label) DESC) WHERE label <> 'x WHERE y';
                CREATE TABLE replay_labels (
                    run_id INTEGER NOT NULL REFERENCES match_runs(id) ON DELETE CASCADE,
                    label TEXT NOT NULL,
                    PRIMARY KEY(run_id, label)
                ) STRICT, WITHOUT ROWID;
            """)
        generate(self.database, self.output)
        hub = (self.output / "rsmx-er.html").read_text()
        embeddings = (self.output / "rsmx-er-embeddings.html").read_text()
        postings = (self.output / "rsmx-er-postings.html").read_text()
        matches = (self.output / "rsmx-er-matches.html").read_text()
        table = anchor("Review Escalations")
        self.assertIn(f'href="rsmx-er-postings.html#keys-{table}"', hub)
        self.assertIn(f'data-fk="fk-{table}--{table}"', hub)
        self.assertIn(f'data-fk="fk-{table}--job_criteria"', hub)
        self.assertIn(f'data-fk="fk-{table}--job_criteria--2"', hub)
        self.assertIn("lower(label) DESC", postings)
        self.assertIn("WHERE label &lt;&gt; &#x27;x WHERE y&#x27;", postings)
        self.assertIn(f'data-node="Review Escalations"', postings)
        self.assertIn('id="keys-replay_labels"', matches)
        self.assertIn('data-column="future_attempts"', embeddings)

    def test_invalid_input_preserves_existing_output(self):
        self.output.mkdir()
        overview = self.output / "rsmx-er.html"
        overview.write_text("previous page")
        empty = self.root / "empty.sqlite3"
        with closing(connect(empty)) as connection:
            connection.execute("PRAGMA user_version = 1")
        with self.assertRaisesRegex(ValueError, "no application tables"):
            generate(empty, self.output)
        self.assertEqual(overview.read_text(), "previous page")

    def check_diagrams(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "generate_er_diagrams.py"
        return subprocess.run(
            [
                sys.executable, str(script), "--check",
                "--database", str(self.database), "--output-dir", str(self.output),
            ],
            capture_output=True, text=True,
        )

    def snapshot_files(self):
        return {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in self.output.iterdir()}

    def test_check_reports_current_stale_and_missing_without_writing(self):
        generate(self.database, self.output)
        before = self.snapshot_files()
        result = self.check_diagrams()
        self.assertEqual(result.returncode, 0)
        self.assertIn("All 9 ER diagram files are up to date", result.stdout)
        self.assertEqual(self.snapshot_files(), before)

        with closing(connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE verification_notes (id INTEGER PRIMARY KEY) STRICT")
        missing = self.output / "rsmx-er-matches.html"
        missing.unlink()
        before = self.snapshot_files()
        database = self.database.read_bytes()
        result = self.check_diagrams()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"Stale: {self.output / 'rsmx-er.html'}", result.stdout)
        self.assertIn(f"Missing: {missing}", result.stdout)
        self.assertEqual(self.snapshot_files(), before)
        self.assertEqual(self.database.read_bytes(), database)

    def test_check_does_not_create_a_missing_output_directory(self):
        result = self.check_diagrams()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.count("Missing:"), 9)
        self.assertFalse(self.output.exists())


class InitDiagramTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database = self.root / "resumx.sqlite3"
        self.output = self.root / "diagrams"
        self.enterContext(patch.object(cli, "DIAGRAMS_DIR", self.output))
        self.enterContext(patch.object(cli, "DATABASE", self.database))

    def run_cli(self, command="init"):
        stdout, stderr = StringIO(), StringIO()
        with patch("sys.argv", ["resumx", command]), redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = cli.main()
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_init_refreshes_diagrams_after_migration_and_skips_no_op(self):
        with patch("resumx.migrate.MIGRATIONS", MIGRATIONS[:5]):
            self.assertEqual(self.run_cli()[0], 0)
        overview = self.output / "rsmx-er.html"
        self.assertNotIn('data-entity="intake_receipts"', overview.read_text())

        status, stdout, _ = self.run_cli()
        self.assertEqual(status, 0)
        self.assertIn("ER diagrams regenerated", stdout)
        self.assertEqual(len(list(self.output.glob("rsmx-er*.html"))), 9)
        self.assertIn('data-entity="intake_receipts"', overview.read_text())
        self.assertIn('data-fk="fk-embedding_queue--experience_items"', overview.read_text())

        with patch("scripts.generate_er_diagrams.generate") as regenerate:
            self.assertEqual(self.run_cli()[0], 0)
        regenerate.assert_not_called()

    def test_init_skips_diagrams_after_failed_migration(self):
        with patch("resumx.migrate._migration_sql", side_effect=ValueError("Broken migration")), \
                patch("scripts.generate_er_diagrams.generate") as regenerate:
            status, _, error = self.run_cli()
        self.assertEqual(status, 1)
        self.assertIn("Broken migration", error)
        regenerate.assert_not_called()
        with closing(connect(self.database)) as connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM sqlite_schema WHERE name='schema_migrations'").fetchone())

    def test_init_reports_diagram_failure_after_commit(self):
        with patch("scripts.generate_er_diagrams.generate", side_effect=PermissionError("Directory is read-only")):
            status, _, error = self.run_cli()
        self.assertEqual(status, 1)
        self.assertIn("Database migrations committed", error)
        self.assertIn("scripts/generate_er_diagrams.py", error)
        with closing(connect(self.database)) as connection:
            latest = connection.execute("SELECT name FROM schema_migrations ORDER BY version DESC LIMIT 1").fetchone()[0]
        self.assertEqual(latest, MIGRATIONS[-1])

    def test_embed_pending_does_not_regenerate_diagrams(self):
        with patch.object(cli, "process_pending", return_value=0), \
                patch("scripts.generate_er_diagrams.generate") as regenerate:
            self.assertEqual(self.run_cli("embed-pending")[0], 0)
        regenerate.assert_not_called()
