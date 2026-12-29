CREATE TABLE match_run_snapshots (
    user_id INTEGER NOT NULL,
    match_run_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    format_version INTEGER NOT NULL CHECK (format_version >= 1),
    inputs_json TEXT NOT NULL,
    vectors BLOB NOT NULL,
    results_json TEXT NOT NULL,
    PRIMARY KEY (user_id, match_run_id),
    FOREIGN KEY (user_id, match_run_id, job_posting_version_id)
        REFERENCES match_runs(user_id, id, job_posting_version_id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TRIGGER match_run_snapshot_no_replace BEFORE INSERT ON match_run_snapshots
WHEN EXISTS (
    SELECT 1 FROM match_run_snapshots WHERE user_id = NEW.user_id AND match_run_id = NEW.match_run_id
) BEGIN
    SELECT RAISE(ABORT, 'Match run snapshot is immutable');
END;

CREATE TRIGGER match_run_snapshot_no_update BEFORE UPDATE ON match_run_snapshots BEGIN
    SELECT RAISE(ABORT, 'Match run snapshot is immutable');
END;

-- During a parent cascade the run has already been removed.
CREATE TRIGGER match_run_snapshot_no_delete BEFORE DELETE ON match_run_snapshots
WHEN EXISTS (SELECT 1 FROM match_runs WHERE user_id = OLD.user_id AND id = OLD.match_run_id) BEGIN
    SELECT RAISE(ABORT, 'Delete the match run to remove its snapshot');
END;

CREATE TRIGGER match_run_no_update_after_capture BEFORE UPDATE ON match_runs
WHEN EXISTS (
    SELECT 1 FROM match_run_snapshots WHERE user_id = OLD.user_id AND match_run_id = OLD.id
) BEGIN
    SELECT RAISE(ABORT, 'Completed match run is immutable');
END;

CREATE TRIGGER match_run_no_replace_after_capture BEFORE INSERT ON match_runs
WHEN EXISTS (
    SELECT 1 FROM match_runs AS r
    JOIN match_run_snapshots AS s ON s.user_id = r.user_id AND s.match_run_id = r.id
    WHERE r.id = NEW.id OR (
        r.user_id = NEW.user_id AND r.job_posting_version_id = NEW.job_posting_version_id
        AND r.embedding_profile_id = NEW.embedding_profile_id AND r.scoring_revision = NEW.scoring_revision
        AND r.as_of_date = NEW.as_of_date AND r.input_sha256 = NEW.input_sha256
    )
) BEGIN
    SELECT RAISE(ABORT, 'Completed match run is immutable');
END;
