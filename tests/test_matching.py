import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from resumx.__main__ import _cache_embedding
from resumx.matching import _credential_matches, get_match_report, run_job_match
from resumx.migrate import connect, initialize


class MatchingTests(unittest.TestCase):
    def test_credential_dates(self):
        criterion = {"credential_kind": "license", "credential_key": "example", "credential_issuer_id": None}
        credential = {"kind": "license", "status": "earned", "credential_key": "example", "name": "Example", "issuer_organization_id": None, "issued_on": "2020-01-01", "expires_on": "2026-12-29"}
        self.assertTrue(_credential_matches(criterion, credential, "2026-12-29"))
        self.assertFalse(_credential_matches(criterion, credential, "2026-12-30"))
        credential["issued_on"] = "2020"
        self.assertFalse(_credential_matches(criterion, credential, "2026-01-01"))

    def test_pending_and_historical_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "db.sqlite"
            initialize(path)
            conn = connect(path)
            with conn:
                conn.executescript("""
                    INSERT INTO users (id) VALUES (1), (2);
                    INSERT INTO source_documents (id,user_id,kind,content) VALUES (1,1,'job_posting','source');
                    INSERT INTO job_postings (id,user_id) VALUES (1,1);
                    INSERT INTO job_posting_versions (id,user_id,job_posting_id,version_no,source_document_id,extraction_revision,title)
                        VALUES (1,1,1,1,1,'test','Analyst');
                    INSERT INTO job_criteria (id,user_id,job_posting_version_id,ordinal,kind,content)
                        VALUES (1,1,1,0,'requirement','Use SQL'), (2,1,1,1,'requirement','Use Python');
                    INSERT INTO experience_items (id,user_id,kind,content,confirmed_at)
                        VALUES (1,1,'activity','Use SQL',CURRENT_TIMESTAMP);
                """)
            self.assertEqual(run_job_match(path, 1, 1)["status"], "indexing_pending")
            vector = struct.pack("<768f", 1.0, *([0.0] * 767))
            profile = conn.execute("SELECT * FROM embedding_profiles").fetchone()
            with conn:
                for target, role, content in ((1, "query", "Use SQL"), (2, "query", "Use Python"), (1, "document", "Use SQL")):
                    digest = hashlib.sha256(profile[f"{role}_template"].format(text=content).encode()).digest()
                    kwargs = {"job_criterion_id" if role == "query" else "experience_id": target}
                    _cache_embedding(conn, profile["id"], 1, role, digest, vector, **kwargs)
            with self.assertRaises(ValueError):
                run_job_match(path, 1, 1, "2026-02-30")
            with conn:
                conn.execute("UPDATE experience_items SET confirmed_at=NULL WHERE id=1")
            empty_report = run_job_match(path, 1, 1, "2026-12-29")
            self.assertEqual([item["status"] for item in empty_report["criteria"]], ["no_evidence", "no_evidence"])
            with conn:
                conn.execute("UPDATE experience_items SET confirmed_at=CURRENT_TIMESTAMP WHERE id=1")
                digest = hashlib.sha256(profile["document_template"].format(text="Use SQL").encode()).digest()
                _cache_embedding(conn, profile["id"], 1, "document", digest, vector, experience_id=1)
            report = run_job_match(path, 1, 1, "2026-12-29")
            self.assertEqual([item["status"] for item in report["criteria"]], ["supported", "unknown"])
            self.assertEqual(report, run_job_match(path, 1, 1, "2026-12-29"))
            with conn:
                conn.execute("UPDATE experience_items SET content='Changed' WHERE id=1")
                conn.execute("UPDATE job_criteria SET content='Changed' WHERE id=1")
            self.assertEqual(report, get_match_report(path, 1, report["match_run_id"]))
            with self.assertRaises(LookupError):
                get_match_report(path, 2, report["match_run_id"])
            conn.close()


if __name__ == "__main__":
    unittest.main()
