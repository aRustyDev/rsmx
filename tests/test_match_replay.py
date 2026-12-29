from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import struct
from tempfile import TemporaryDirectory
import unittest

from resumx.match_replay import (
    CriterionInput,
    CriterionOutcome,
    Evidence,
    ExperienceInput,
    MatchInputs,
    MatchOutcome,
    ReplayMismatch,
    ReplayUnavailable,
    replay_run,
    save_completed_run,
)
from resumx.migrate import connect, initialize


def vector(x, y):
    return struct.pack("<768f", x, y, *([0] * 766))


def fixture_scorer(payload, rankings):
    by_id = {item["id"]: item["facts"] for item in payload["experiences"]}
    weight = payload["scoring_settings"]["weight"]
    outcomes = []
    for criterion in payload["criteria"]:
        hits = rankings[criterion["id"]]
        score = (1 - hits[0].distance) * weight
        evidence = tuple(
            Evidence("experience_item", hit.experience_id, by_id[hit.experience_id]["content"])
            for hit in hits
        ) + tuple(
            Evidence("credential", item["id"], item["facts"]["name"])
            for item in payload["credentials"] if item["id"] in criterion["credential_ids"]
        )
        outcomes.append(CriterionOutcome(criterion["id"], "supported", score, criterion["facts"]["content"], evidence))
    return MatchOutcome(sum(item.score for item in outcomes) / len(outcomes), tuple(outcomes))


class ReplayTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "match.sqlite3"
        initialize(self.path)
        self.conn = connect(self.path)
        self.addCleanup(self.conn.close)
        self.conn.executescript("""
            INSERT INTO users (id) VALUES (1), (2);
            INSERT INTO source_documents (id,user_id,kind,content) VALUES (11,1,'job_posting','Source');
            INSERT INTO job_postings (id,user_id) VALUES (11,1);
            INSERT INTO job_posting_versions (
                id,user_id,job_posting_id,version_no,source_document_id,extraction_revision,title
            ) VALUES (11,1,11,1,11,'v1','Analyst');
            INSERT INTO job_criteria (id,user_id,job_posting_version_id,ordinal,kind,content)
                VALUES (11,1,11,0,'requirement','Original criterion'),
                       (12,1,11,1,'requirement','Second criterion');
            INSERT INTO experience_items (id,user_id,kind,content)
                VALUES (21,1,'activity','Original evidence'), (22,1,'activity','Other evidence'),
                       (23,1,'project','Outside top results'), (24,2,'activity','Different owner');
            INSERT INTO credentials (id,user_id,kind,name)
                VALUES (31,1,'degree','Original credential'), (32,2,'degree','Different owner');
        """)
        profile_id = self.conn.execute("SELECT id FROM embedding_profiles").fetchone()[0]
        self.inputs = MatchInputs(
            user_id=1, job_posting_version_id=11, embedding_profile_id=profile_id,
            as_of_date="2026-12-29", scoring_revision="fixture-v1", top_k=2,
            criteria={
                11: CriterionInput({"content": "Original criterion"}, vector(1, 0), (23, 22, 21), (31,)),
                12: CriterionInput({"content": "Second criterion"}, vector(1, 0), (21, 23)),
            },
            experiences={
                21: ExperienceInput({"content": "Original evidence", "skills": ["sql"]}, vector(1, 0)),
                22: ExperienceInput({"content": "Other evidence"}, vector(1, 0)),
                23: ExperienceInput({"content": "Outside top results"}, vector(0, 1)),
            },
            credentials={31: {"name": "Original credential"}},
            applicant_facts={"start_date": "2022-02"},
            scoring_settings={"weight": 0.9},
        )
        self.scorers = {"fixture-v1": fixture_scorer}

    def test_replays_offline_after_source_and_cache_changes(self):
        with self.conn:
            self.conn.execute("""
                INSERT INTO embedding_inputs (id,user_id,profile_id,dimensions,encoding_role,input_sha256,experience_id)
                VALUES (1,1,?,768,'document',zeroblob(32),21)
            """, (self.inputs.embedding_profile_id,))
            self.conn.execute("INSERT INTO embedding_vectors_768 (input_id,embedding) VALUES (1,?)", (vector(1, 0),))
        run_id = save_completed_run(self.conn, self.inputs, fixture_scorer)
        self.assertEqual(run_id, save_completed_run(self.conn, self.inputs, fixture_scorer))
        first = replay_run(self.conn, 1, run_id, self.scorers)
        self.assertEqual([hit.experience_id for hit in first.rankings[11]], [21, 22])
        self.assertEqual([hit.experience_id for hit in first.rankings[12]], [21, 23])
        self.assertEqual(first.rankings[12][1].distance, 1.0)
        self.assertEqual(first.outcome.overall_score, 0.9)
        self.assertEqual(self.conn.execute("SELECT length(vectors) FROM match_run_snapshots").fetchone()[0], 2 * 3072)
        self.assertIn('"experience_ids":[21,22,23]', self.conn.execute("SELECT inputs_json FROM match_run_snapshots").fetchone()[0])
        with self.conn:
            self.conn.execute("UPDATE job_criteria SET content='Different requirement' WHERE id=11")
            self.conn.execute("UPDATE experience_items SET content='Different evidence' WHERE id=21")
            self.conn.execute("UPDATE credentials SET name='Different credential' WHERE id=31")
            self.conn.execute("UPDATE embedding_profiles SET query_template='Different recipe'")
            self.conn.execute("UPDATE embedding_vectors_768 SET embedding=?", (vector(-1, 0),))
            self.conn.execute("DELETE FROM job_criteria WHERE id=12")
        self.assertEqual(replay_run(self.conn, 1, run_id, self.scorers), first)
        self.assertEqual(first.outcome.criteria[0].evidence[0].excerpt, "Original evidence")
        self.assertEqual(first.outcome.criteria[0].evidence[-1].excerpt, "Original credential")
        with self.assertRaises(LookupError):
            replay_run(self.conn, 2, run_id, self.scorers)
        with self.assertRaises(ReplayUnavailable):
            replay_run(self.conn, 1, run_id, {})
        with self.assertRaises(ReplayMismatch):
            replay_run(self.conn, 1, run_id, {
                "fixture-v1": lambda payload, ranks: replace(fixture_scorer(payload, ranks), overall_score=0.2)
            })

    def test_save_rejects_ineligible_and_foreign_owner_evidence(self):
        def wrong_evidence(payload, rankings):
            result = fixture_scorer(payload, rankings)
            bad = replace(result.criteria[0], evidence=(Evidence("experience_item", 24, "Other user"),))
            return replace(result, criteria=(bad, result.criteria[1]))

        with self.assertRaisesRegex(ValueError, "outside its captured eligibility"):
            save_completed_run(self.conn, self.inputs, wrong_evidence)
        wrong_owner = replace(self.inputs, experiences={**self.inputs.experiences, 24: self.inputs.experiences[21]})
        with self.assertRaisesRegex(ValueError, "outside this match scope"):
            save_completed_run(self.conn, wrong_owner, fixture_scorer)
        missing_vector = replace(self.inputs, experiences={21: self.inputs.experiences[21]})
        with self.assertRaisesRegex(ValueError, "missing from the captured inputs"):
            save_completed_run(self.conn, missing_vector, fixture_scorer)

    def test_invalid_result_rolls_back_run_and_earlier_evidence(self):
        def invalid_result(payload, rankings):
            result = fixture_scorer(payload, rankings)
            return replace(result, criteria=(result.criteria[0], replace(result.criteria[1], score=2)))

        with self.assertRaises(sqlite3.IntegrityError):
            save_completed_run(self.conn, self.inputs, invalid_result)
        for table in ("match_runs", "criterion_matches", "criterion_match_evidence", "match_run_snapshots"):
            self.assertEqual(self.conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_save_commits_on_explicit_autocommit_connection(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            run_id = save_completed_run(conn, self.inputs, fixture_scorer)
            self.assertFalse(conn.in_transaction)
            self.assertEqual(replay_run(self.conn, 1, run_id, self.scorers).outcome.overall_score, 0.9)

    def test_legacy_run_is_readable_but_has_no_replay(self):
        with self.conn:
            self.conn.execute("""
                INSERT INTO match_runs
                (id,user_id,job_posting_version_id,embedding_profile_id,scoring_revision,as_of_date,input_sha256)
                VALUES (42,1,11,?,'old','2026-12-01',zeroblob(32))
            """, (self.inputs.embedding_profile_id,))
        with self.assertRaisesRegex(ReplayUnavailable, "predates replay snapshots"):
            replay_run(self.conn, 1, 42, self.scorers)
        self.assertIsNotNone(self.conn.execute("SELECT id FROM match_runs WHERE id=42").fetchone())

    def test_snapshot_is_immutable_and_follows_parent_deletion(self):
        run_id = save_completed_run(self.conn, self.inputs, fixture_scorer)
        for sql in (
            "DELETE FROM match_run_snapshots",
            "UPDATE match_run_snapshots SET vectors=X'00'",
            "INSERT OR REPLACE INTO match_run_snapshots SELECT * FROM match_run_snapshots",
            "UPDATE match_runs SET overall_score=0",
            "INSERT OR REPLACE INTO match_runs SELECT * FROM match_runs",
        ):
            with self.assertRaises(sqlite3.IntegrityError), self.conn:
                self.conn.execute(sql)
        with self.conn:
            self.conn.execute("DELETE FROM match_runs WHERE id=?", (run_id,))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM match_run_snapshots").fetchone()[0], 0)
        save_completed_run(self.conn, self.inputs, fixture_scorer)
        with self.conn:
            self.conn.execute("DELETE FROM users WHERE id=1")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM match_run_snapshots").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
