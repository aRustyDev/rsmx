DROP TRIGGER queue_job_criterion_insert;
DROP TRIGGER queue_job_criterion_update;
DROP TRIGGER queue_resume_version_insert;
DROP TRIGGER queue_resume_version_update;

CREATE TABLE embedding_queue_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_criterion_id INTEGER,
    resume_version_id INTEGER,
    CHECK ((job_criterion_id IS NOT NULL) + (resume_version_id IS NOT NULL) = 1),
    UNIQUE (user_id, job_criterion_id),
    UNIQUE (user_id, resume_version_id),
    FOREIGN KEY (user_id, job_criterion_id)
        REFERENCES job_criteria(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, resume_version_id)
        REFERENCES resume_versions(user_id, id) ON DELETE CASCADE
) STRICT;

INSERT INTO embedding_queue_new (id, user_id, job_criterion_id, resume_version_id)
SELECT id, user_id, job_criterion_id, resume_version_id FROM embedding_queue;

-- The last allocated ID can exceed the largest remaining ID, even for an empty queue.
INSERT INTO sqlite_sequence (name, seq)
SELECT 'embedding_queue_new', seq FROM sqlite_sequence
WHERE name = 'embedding_queue'
  AND NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'embedding_queue_new');
UPDATE sqlite_sequence
SET seq = max(seq, coalesce((SELECT seq FROM sqlite_sequence WHERE name = 'embedding_queue'), 0))
WHERE name = 'embedding_queue_new';

DROP TABLE embedding_queue;
ALTER TABLE embedding_queue_new RENAME TO embedding_queue;

CREATE INDEX embedding_inputs_by_job_criterion
    ON embedding_inputs(user_id, job_criterion_id) WHERE job_criterion_id IS NOT NULL;
CREATE INDEX embedding_inputs_by_resume_version
    ON embedding_inputs(user_id, resume_version_id) WHERE resume_version_id IS NOT NULL;

CREATE TRIGGER queue_job_criterion_insert AFTER INSERT ON job_criteria BEGIN
    INSERT INTO embedding_queue(user_id, job_criterion_id) VALUES (NEW.user_id, NEW.id);
END;
CREATE TRIGGER queue_job_criterion_update AFTER UPDATE OF content ON job_criteria
WHEN OLD.content IS NOT NEW.content BEGIN
    DELETE FROM embedding_inputs WHERE user_id = NEW.user_id AND job_criterion_id = NEW.id;
    DELETE FROM embedding_queue WHERE user_id = NEW.user_id AND job_criterion_id = NEW.id;
    INSERT INTO embedding_queue(user_id, job_criterion_id) VALUES (NEW.user_id, NEW.id);
END;
CREATE TRIGGER queue_resume_version_insert AFTER INSERT ON resume_versions BEGIN
    INSERT INTO embedding_queue(user_id, resume_version_id) VALUES (NEW.user_id, NEW.id);
END;
CREATE TRIGGER queue_resume_version_update AFTER UPDATE OF rendered_text ON resume_versions
WHEN OLD.rendered_text IS NOT NEW.rendered_text BEGIN
    DELETE FROM embedding_inputs WHERE user_id = NEW.user_id AND resume_version_id = NEW.id;
    DELETE FROM embedding_queue WHERE user_id = NEW.user_id AND resume_version_id = NEW.id;
    INSERT INTO embedding_queue(user_id, resume_version_id) VALUES (NEW.user_id, NEW.id);
END;
