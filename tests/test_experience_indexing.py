import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from resumx.__main__ import process_pending
from resumx.migrate import connect, initialize
from resumx.worker import queue_status


class ExperienceIndexingTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "data.sqlite3"
        initialize(self.path)
        with connect(self.path) as conn:
            conn.execute("INSERT INTO users(id) VALUES (1)")
            conn.execute("""INSERT INTO experience_items(id,user_id,kind,content,confirmed_at)
                            VALUES (1,1,'achievement','First achievement',CURRENT_TIMESTAMP)""")

    def test_confirmed_experience_is_indexed_and_edit_requeues(self):
        with patch("resumx.__main__.model_revision", return_value="c21dd30c1e38444d3b4faa091407b6fa97221447b4965d74931d43d7f09bbbfd"), \
             patch("resumx.__main__.embed", return_value=struct.pack("<768f", 1, *([0] * 767))):
            self.assertEqual(process_pending(self.path), 1)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_inputs WHERE experience_id=1").fetchone()[0], 1)
            conn.execute("UPDATE experience_items SET content='Changed' WHERE id=1")
            self.assertEqual(conn.execute("SELECT count(*) FROM embedding_inputs WHERE experience_id=1").fetchone()[0], 0)
            self.assertEqual(queue_status(conn, 1), {"pending": 1, "failed": 0})

    def test_failed_indexing_retains_retryable_job_without_source_text(self):
        with patch("resumx.__main__.model_revision", side_effect=RuntimeError("secret source text")):
            with self.assertRaises(RuntimeError):
                process_pending(self.path)
        with connect(self.path) as conn:
            self.assertEqual(queue_status(conn, 1), {"pending": 0, "failed": 1})
            self.assertNotIn("secret", conn.execute("SELECT last_error FROM embedding_queue").fetchone()[0])
            self.assertIsNone(conn.execute("SELECT claim_token FROM embedding_queue").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
