-- Resumx initial migration, SQLite 3.37 or later.
-- Application connections must also enable foreign_keys before transactions.
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

-- Capture the exact text used for extraction. Preserve previous captures.
-- All source offsets are zero-based Unicode code-point ranges [start, end).
CREATE TABLE source_documents (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('job_posting', 'resume', 'notes', 'credential', 'other')),
    source_uri TEXT,
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id)
) STRICT;

CREATE TABLE organizations (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    UNIQUE (user_id, id)
) STRICT;

-- Industry or sector tags such as technology, government, and nonprofit.
CREATE TABLE organization_industries (
    user_id INTEGER NOT NULL,
    organization_id INTEGER NOT NULL,
    industry_key TEXT NOT NULL CHECK (length(trim(industry_key)) > 0),
    PRIMARY KEY (user_id, organization_id, industry_key),
    FOREIGN KEY (user_id, organization_id) REFERENCES organizations(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE job_postings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_key TEXT,
    external_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id),
    UNIQUE (user_id, source_key, external_id),
    CHECK (external_id IS NULL OR source_key IS NOT NULL)
) STRICT;

-- Insert a new version on a source change, re-extraction, or correction.
-- The largest version_no is current. Insert the complete version in one transaction.
CREATE TABLE job_posting_versions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    job_posting_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL CHECK (version_no >= 1),
    source_document_id INTEGER NOT NULL,
    extraction_revision TEXT NOT NULL,
    organization_id INTEGER,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    career_track TEXT CHECK (career_track IN ('individual_contributor', 'people_manager', 'mixed')),
    seniority_label TEXT,
    work_arrangement TEXT CHECK (work_arrangement IN ('onsite', 'hybrid', 'remote')),
    remote_eligibility TEXT CHECK (remote_eligibility IN ('global', 'geographic')),
    compensation_text TEXT,
    compensation_min_minor INTEGER CHECK (compensation_min_minor >= 0),
    compensation_max_minor INTEGER CHECK (compensation_max_minor >= 0),
    compensation_currency TEXT CHECK (compensation_currency GLOB '[A-Z][A-Z][A-Z]'),
    compensation_period TEXT CHECK (compensation_period IN ('hour', 'day', 'week', 'month', 'year', 'one_time')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id),
    UNIQUE (user_id, job_posting_id, version_no),
    FOREIGN KEY (user_id, job_posting_id) REFERENCES job_postings(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, source_document_id) REFERENCES source_documents(user_id, id),
    FOREIGN KEY (user_id, organization_id) REFERENCES organizations(user_id, id),
    CHECK (
        remote_eligibility IS NULL
        OR (work_arrangement IS NOT NULL AND work_arrangement IN ('hybrid', 'remote'))
    ),
    CHECK (
        (compensation_min_minor IS NULL AND compensation_max_minor IS NULL)
        OR (compensation_currency IS NOT NULL AND compensation_period IS NOT NULL)
    ),
    CHECK (compensation_min_minor <= compensation_max_minor)
) STRICT;

CREATE TABLE job_locations (
    user_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    purpose TEXT NOT NULL CHECK (purpose IN ('worksite', 'remote_eligibility')),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    country_code TEXT CHECK (country_code GLOB '[A-Z][A-Z]'),
    region_code TEXT,
    city TEXT,
    PRIMARY KEY (user_id, job_posting_version_id, ordinal),
    FOREIGN KEY (user_id, job_posting_version_id)
        REFERENCES job_posting_versions(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE job_sections (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    scope TEXT NOT NULL CHECK (scope IN ('about_org', 'about_team', 'about_role', 'other')),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    source_start INTEGER,
    source_end INTEGER,
    UNIQUE (user_id, id),
    UNIQUE (user_id, job_posting_version_id, ordinal),
    FOREIGN KEY (user_id, job_posting_version_id)
        REFERENCES job_posting_versions(user_id, id) ON DELETE CASCADE,
    CHECK (
        (source_start IS NULL AND source_end IS NULL)
        OR (source_start IS NOT NULL AND source_end IS NOT NULL
            AND source_start >= 0 AND source_end > source_start)
    )
) STRICT;

CREATE TABLE job_criteria (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    kind TEXT NOT NULL CHECK (kind IN ('responsibility', 'requirement', 'credential')),
    priority TEXT NOT NULL DEFAULT 'unspecified'
        CHECK (priority IN ('required', 'preferred', 'unspecified')),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    min_experience_months INTEGER CHECK (min_experience_months > 0),
    credential_kind TEXT CHECK (credential_kind IN ('degree', 'certification', 'license', 'certificate', 'other')),
    credential_key TEXT,
    credential_issuer_id INTEGER,
    source_start INTEGER,
    source_end INTEGER,
    UNIQUE (user_id, id),
    UNIQUE (user_id, job_posting_version_id, id),
    UNIQUE (user_id, job_posting_version_id, ordinal),
    FOREIGN KEY (user_id, job_posting_version_id)
        REFERENCES job_posting_versions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, credential_issuer_id) REFERENCES organizations(user_id, id),
    CHECK (kind <> 'credential' OR min_experience_months IS NULL),
    CHECK (
        kind = 'credential'
        OR (credential_kind IS NULL AND credential_key IS NULL AND credential_issuer_id IS NULL)
    ),
    CHECK (
        (source_start IS NULL AND source_end IS NULL)
        OR (source_start IS NOT NULL AND source_end IS NOT NULL
            AND source_start >= 0 AND source_end > source_start)
    )
) STRICT;

-- Dates in applicant history preserve source precision (YYYY, YYYY-MM, YYYY-MM-DD).
-- Validate calendars and precision-aware date ranges in the application.
CREATE TABLE positions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    organization_id INTEGER,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    career_track TEXT CHECK (career_track IN ('individual_contributor', 'people_manager', 'mixed')),
    seniority_label TEXT,
    summary TEXT,
    start_date TEXT,
    end_date TEXT,
    is_current INTEGER CHECK (is_current IN (0, 1)),
    UNIQUE (user_id, id),
    FOREIGN KEY (user_id, organization_id) REFERENCES organizations(user_id, id),
    CHECK (is_current IS NOT 1 OR end_date IS NULL)
) STRICT;

CREATE TABLE position_responsibilities (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    position_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    UNIQUE (user_id, id),
    UNIQUE (user_id, position_id, ordinal),
    FOREIGN KEY (user_id, position_id) REFERENCES positions(user_id, id) ON DELETE CASCADE
) STRICT;

CREATE TABLE experience_items (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    position_id INTEGER,
    kind TEXT NOT NULL CHECK (kind IN ('activity', 'achievement', 'project')),
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    start_date TEXT,
    end_date TEXT,
    source_document_id INTEGER,
    source_start INTEGER,
    source_end INTEGER,
    confirmed_at TEXT,
    UNIQUE (user_id, id),
    FOREIGN KEY (user_id, position_id) REFERENCES positions(user_id, id),
    FOREIGN KEY (user_id, source_document_id) REFERENCES source_documents(user_id, id),
    CHECK (
        (source_start IS NULL AND source_end IS NULL)
        OR (source_document_id IS NOT NULL AND source_start IS NOT NULL
            AND source_end IS NOT NULL AND source_start >= 0 AND source_end > source_start)
    )
) STRICT;

CREATE TABLE credentials (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    issuer_organization_id INTEGER,
    kind TEXT NOT NULL CHECK (kind IN ('degree', 'certification', 'license', 'certificate', 'other')),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    credential_key TEXT,
    description TEXT,
    issued_on TEXT,
    expires_on TEXT,
    status TEXT CHECK (status IN ('in_progress', 'earned', 'inactive', 'revoked')),
    source_document_id INTEGER,
    confirmed_at TEXT,
    UNIQUE (user_id, id),
    FOREIGN KEY (user_id, issuer_organization_id) REFERENCES organizations(user_id, id),
    FOREIGN KEY (user_id, source_document_id) REFERENCES source_documents(user_id, id)
) STRICT;

-- Shared vocabulary. Candidate-specific claims live in experience_skills.
CREATE TABLE skills (
    id INTEGER PRIMARY KEY,
    skill_key TEXT NOT NULL UNIQUE CHECK (length(trim(skill_key)) > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0)
) STRICT;

-- Tags aid retrieval. A list of tags carries no AND/OR semantics.
CREATE TABLE job_criterion_skills (
    user_id INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    skill_id INTEGER NOT NULL REFERENCES skills(id),
    PRIMARY KEY (user_id, criterion_id, skill_id),
    FOREIGN KEY (user_id, criterion_id) REFERENCES job_criteria(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE experience_skills (
    user_id INTEGER NOT NULL,
    experience_id INTEGER NOT NULL,
    skill_id INTEGER NOT NULL REFERENCES skills(id),
    PRIMARY KEY (user_id, experience_id, skill_id),
    FOREIGN KEY (user_id, experience_id) REFERENCES experience_items(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

-- Edit a reusable intro or bullet by inserting a new row.
CREATE TABLE resume_intros (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    UNIQUE (user_id, id)
) STRICT;

CREATE TABLE resume_bullets (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    perspective TEXT,
    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
    UNIQUE (user_id, id)
) STRICT;

-- Create each bullet and its one or more evidence links in the same transaction.
CREATE TABLE resume_bullet_sources (
    user_id INTEGER NOT NULL,
    bullet_id INTEGER NOT NULL,
    experience_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, bullet_id, experience_id),
    FOREIGN KEY (user_id, bullet_id) REFERENCES resume_bullets(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, experience_id) REFERENCES experience_items(user_id, id)
) STRICT, WITHOUT ROWID;

CREATE TABLE resumes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id)
) STRICT;

CREATE TABLE resume_versions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    resume_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL CHECK (version_no >= 1),
    intro_id INTEGER,
    target_job_version_id INTEGER,
    rendered_text TEXT NOT NULL CHECK (length(trim(rendered_text)) > 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id),
    UNIQUE (user_id, resume_id, version_no),
    FOREIGN KEY (user_id, resume_id) REFERENCES resumes(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, intro_id) REFERENCES resume_intros(user_id, id),
    FOREIGN KEY (user_id, target_job_version_id) REFERENCES job_posting_versions(user_id, id)
) STRICT;

CREATE TABLE resume_version_bullets (
    user_id INTEGER NOT NULL,
    resume_version_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    bullet_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, resume_version_id, ordinal),
    UNIQUE (user_id, resume_version_id, bullet_id),
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, bullet_id) REFERENCES resume_bullets(user_id, id)
) STRICT, WITHOUT ROWID;

CREATE TABLE resume_version_credentials (
    user_id INTEGER NOT NULL,
    resume_version_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    credential_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, resume_version_id, ordinal),
    UNIQUE (user_id, resume_version_id, credential_id),
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, credential_id) REFERENCES credentials(user_id, id)
) STRICT, WITHOUT ROWID;

-- An immutable profile names the exact model, output width, and input recipe.
-- Encoders emit finite, nonzero Float32 vectors, L2-normalized after projection.
CREATE TABLE embedding_profiles (
    id INTEGER PRIMARY KEY,
    profile_key TEXT NOT NULL UNIQUE,
    model_name TEXT NOT NULL,
    model_revision TEXT NOT NULL,
    dimensions INTEGER NOT NULL CHECK (dimensions > 0),
    query_template TEXT NOT NULL,
    document_template TEXT NOT NULL,
    recipe_revision TEXT NOT NULL,
    UNIQUE (id, dimensions)
) STRICT;

-- Default text-only retrieval profile. Select it by profile_key.
-- Use the query recipe for job criteria and the document recipe for experience items.
-- model_revision pins the Ollama manifest digest for this text-only model tag.
INSERT INTO embedding_profiles (
    profile_key, model_name, model_revision, dimensions,
    query_template, document_template, recipe_revision
) VALUES (
    'embeddinggemma-2-text-768-v1',
    'embeddinggemma-2:270m-q8_0-text',
    'c21dd30c1e38444d3b4faa091407b6fa97221447b4965d74931d43d7f09bbbfd',
    768,
    'task: search result | query: {text}',
    'title: none | text: {text}',
    'v1'
);

-- Digest the exact rendered input. Replace the cached vector and input digest
-- together. Recheck the current input before committing an async embedding.
CREATE TABLE embedding_inputs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id INTEGER NOT NULL,
    dimensions INTEGER NOT NULL,
    encoding_role TEXT NOT NULL CHECK (encoding_role IN ('query', 'document')),
    input_sha256 BLOB NOT NULL CHECK (length(input_sha256) = 32),
    job_posting_version_id INTEGER,
    job_section_id INTEGER,
    job_criterion_id INTEGER,
    position_id INTEGER,
    position_responsibility_id INTEGER,
    experience_id INTEGER,
    credential_id INTEGER,
    resume_intro_id INTEGER,
    resume_bullet_id INTEGER,
    resume_version_id INTEGER,
    target_kind TEXT GENERATED ALWAYS AS (
        CASE
            WHEN job_posting_version_id IS NOT NULL THEN 'job_posting_version'
            WHEN job_section_id IS NOT NULL THEN 'job_section'
            WHEN job_criterion_id IS NOT NULL THEN 'job_criterion'
            WHEN position_id IS NOT NULL THEN 'position'
            WHEN position_responsibility_id IS NOT NULL THEN 'position_responsibility'
            WHEN experience_id IS NOT NULL THEN 'experience_item'
            WHEN credential_id IS NOT NULL THEN 'credential'
            WHEN resume_intro_id IS NOT NULL THEN 'resume_intro'
            WHEN resume_bullet_id IS NOT NULL THEN 'resume_bullet'
            WHEN resume_version_id IS NOT NULL THEN 'resume_version'
        END
    ) VIRTUAL NOT NULL,
    target_id INTEGER GENERATED ALWAYS AS (
        coalesce(job_posting_version_id, job_section_id, job_criterion_id, position_id,
                 position_responsibility_id, experience_id, credential_id,
                 resume_intro_id, resume_bullet_id, resume_version_id)
    ) VIRTUAL NOT NULL,
    CHECK (
        (job_posting_version_id IS NOT NULL) + (job_section_id IS NOT NULL)
        + (job_criterion_id IS NOT NULL) + (position_id IS NOT NULL)
        + (position_responsibility_id IS NOT NULL) + (experience_id IS NOT NULL)
        + (credential_id IS NOT NULL) + (resume_intro_id IS NOT NULL)
        + (resume_bullet_id IS NOT NULL) + (resume_version_id IS NOT NULL) = 1
    ),
    UNIQUE (id, dimensions),
    UNIQUE (user_id, profile_id, encoding_role, target_kind, target_id),
    FOREIGN KEY (profile_id, dimensions) REFERENCES embedding_profiles(id, dimensions),
    FOREIGN KEY (user_id, job_posting_version_id)
        REFERENCES job_posting_versions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, job_section_id) REFERENCES job_sections(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, job_criterion_id) REFERENCES job_criteria(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, position_id) REFERENCES positions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, position_responsibility_id)
        REFERENCES position_responsibilities(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, experience_id) REFERENCES experience_items(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, credential_id) REFERENCES credentials(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, resume_intro_id) REFERENCES resume_intros(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, resume_bullet_id) REFERENCES resume_bullets(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE
) STRICT;

-- One physical vector table per dimension. For another width, copy only this
-- definition with the new table name, dimension, and byte-length check.
-- For sqlite-vector scans, initialize this column on each search connection:
-- SELECT vector_init('embedding_vectors_768', 'embedding', 'type=FLOAT32,dimension=768,distance=COSINE');
-- The rowid returned by vector_full_scan is the embedding input ID.
--
-- Example exact retrieval for a criterion using the query recipe of :profile_id.
-- First fetch the cached document vectors for this applicant and profile:
-- SELECT i.target_id AS experience_id, v.embedding
-- FROM embedding_inputs AS i
-- JOIN embedding_vectors_768 AS v ON v.input_id = i.id
-- WHERE i.user_id = :user_id AND i.profile_id = :profile_id
--   AND i.encoding_role = 'document' AND i.target_kind = 'experience_item';
--
-- In the application, decode each returned BLOB as 768 Float32 values and
-- compute exact cosine distance from the criterion vector:
--   distance = 1 - dot(query, candidate) / (norm(query) * norm(candidate))
-- Rank by distance ascending, then experience_id ascending, and take the
-- first :result_limit results after scoring all returned candidates.
CREATE TABLE embedding_vectors_768 (
    input_id INTEGER PRIMARY KEY,
    dimensions INTEGER NOT NULL DEFAULT 768 CHECK (dimensions = 768),
    embedding BLOB NOT NULL CHECK (length(embedding) = 4 * dimensions),
    FOREIGN KEY (input_id, dimensions) REFERENCES embedding_inputs(id, dimensions) ON DELETE CASCADE
) STRICT;

-- Persist completed, explainable match runs. as_of_date is a full ISO date.
-- Hash the matching inputs including current applicant facts and skill tags.
CREATE TABLE match_runs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    embedding_profile_id INTEGER NOT NULL REFERENCES embedding_profiles(id),
    scoring_revision TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    input_sha256 BLOB NOT NULL CHECK (length(input_sha256) = 32),
    overall_score REAL CHECK (overall_score BETWEEN 0 AND 1),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, id, job_posting_version_id),
    UNIQUE (user_id, job_posting_version_id, embedding_profile_id, scoring_revision, as_of_date, input_sha256),
    FOREIGN KEY (user_id, job_posting_version_id)
        REFERENCES job_posting_versions(user_id, id) ON DELETE CASCADE
) STRICT;

CREATE TABLE criterion_matches (
    user_id INTEGER NOT NULL,
    match_run_id INTEGER NOT NULL,
    job_posting_version_id INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('supported', 'partial', 'no_evidence', 'unknown', 'conflict')),
    score REAL CHECK (score BETWEEN 0 AND 1),
    explanation TEXT,
    PRIMARY KEY (user_id, match_run_id, criterion_id),
    FOREIGN KEY (user_id, match_run_id, job_posting_version_id)
        REFERENCES match_runs(user_id, id, job_posting_version_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, job_posting_version_id, criterion_id)
        REFERENCES job_criteria(user_id, job_posting_version_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE criterion_match_evidence (
    user_id INTEGER NOT NULL,
    match_run_id INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    experience_id INTEGER,
    credential_id INTEGER,
    evidence_excerpt TEXT NOT NULL CHECK (length(trim(evidence_excerpt)) > 0),
    PRIMARY KEY (user_id, match_run_id, criterion_id, ordinal),
    FOREIGN KEY (user_id, match_run_id, criterion_id)
        REFERENCES criterion_matches(user_id, match_run_id, criterion_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, experience_id) REFERENCES experience_items(user_id, id),
    FOREIGN KEY (user_id, credential_id) REFERENCES credentials(user_id, id),
    CHECK ((experience_id IS NOT NULL) + (credential_id IS NOT NULL) = 1)
) STRICT, WITHOUT ROWID;

CREATE INDEX job_posting_versions_by_source
    ON job_posting_versions(user_id, source_document_id);
CREATE INDEX positions_by_organization ON positions(user_id, organization_id);
CREATE INDEX experience_items_by_position ON experience_items(user_id, position_id);
CREATE INDEX credentials_by_key ON credentials(user_id, kind, credential_key);
CREATE INDEX experience_skills_by_skill ON experience_skills(user_id, skill_id, experience_id);
CREATE INDEX job_criteria_by_kind_priority
    ON job_criteria(user_id, job_posting_version_id, kind, priority);
CREATE INDEX resume_bullet_sources_by_experience ON resume_bullet_sources(user_id, experience_id);
CREATE INDEX resume_version_bullets_by_bullet ON resume_version_bullets(user_id, bullet_id);
CREATE INDEX resume_version_credentials_by_credential ON resume_version_credentials(user_id, credential_id);
CREATE INDEX match_runs_by_job_version
    ON match_runs(user_id, job_posting_version_id, created_at DESC, id DESC);
CREATE INDEX criterion_match_evidence_by_experience
    ON criterion_match_evidence(user_id, experience_id)
    WHERE experience_id IS NOT NULL;
CREATE INDEX criterion_match_evidence_by_credential
    ON criterion_match_evidence(user_id, credential_id)
    WHERE credential_id IS NOT NULL;

COMMIT;
