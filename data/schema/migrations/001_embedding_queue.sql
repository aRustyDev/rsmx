CREATE TABLE IF NOT EXISTS embedding_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_criterion_id INTEGER REFERENCES job_criteria(id) ON DELETE CASCADE,
    resume_version_id INTEGER REFERENCES resume_versions(id) ON DELETE CASCADE,
    CHECK ((job_criterion_id IS NOT NULL) + (resume_version_id IS NOT NULL) = 1),
    UNIQUE (job_criterion_id),
    UNIQUE (resume_version_id)
) STRICT;

CREATE TRIGGER IF NOT EXISTS queue_job_criterion_insert AFTER INSERT ON job_criteria BEGIN
    INSERT INTO embedding_queue(user_id, job_criterion_id) VALUES (NEW.user_id, NEW.id);
END;
DROP TRIGGER IF EXISTS queue_job_criterion_update;
CREATE TRIGGER queue_job_criterion_update AFTER UPDATE OF content ON job_criteria BEGIN
    DELETE FROM embedding_inputs WHERE job_criterion_id = NEW.id;
    DELETE FROM embedding_queue WHERE job_criterion_id = NEW.id;
    INSERT INTO embedding_queue(user_id, job_criterion_id) VALUES (NEW.user_id, NEW.id);
END;
CREATE TRIGGER IF NOT EXISTS queue_resume_version_insert AFTER INSERT ON resume_versions BEGIN
    INSERT INTO embedding_queue(user_id, resume_version_id) VALUES (NEW.user_id, NEW.id);
END;
DROP TRIGGER IF EXISTS queue_resume_version_update;
CREATE TRIGGER queue_resume_version_update AFTER UPDATE OF rendered_text ON resume_versions BEGIN
    DELETE FROM embedding_inputs WHERE resume_version_id = NEW.id;
    DELETE FROM embedding_queue WHERE resume_version_id = NEW.id;
    INSERT INTO embedding_queue(user_id, resume_version_id) VALUES (NEW.user_id, NEW.id);
END;
