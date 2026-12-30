CREATE TABLE resume_version_composition (
    user_id INTEGER NOT NULL,
    resume_version_id INTEGER NOT NULL,
    contact_json TEXT NOT NULL CHECK (json_valid(contact_json)),
    history_json TEXT NOT NULL CHECK (json_valid(history_json)),
    PRIMARY KEY (user_id, resume_version_id),
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;

CREATE TABLE resume_imports (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    content_digest TEXT NOT NULL,
    file_digest TEXT,
    filename TEXT NOT NULL,
    resume_version_id INTEGER NOT NULL,
    source_document_id INTEGER NOT NULL,
    UNIQUE (user_id, id),
    UNIQUE (user_id, content_digest),
    UNIQUE (user_id, file_digest),
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, source_document_id) REFERENCES source_documents(user_id, id)
) STRICT;

CREATE TABLE resume_import_bullet_origins (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    import_id INTEGER NOT NULL,
    bullet_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    source_start INTEGER NOT NULL CHECK (source_start >= 0),
    source_end INTEGER NOT NULL CHECK (source_end > source_start),
    section TEXT NOT NULL,
    context_key TEXT NOT NULL,
    context TEXT NOT NULL,
    role TEXT,
    organization TEXT,
    dates TEXT,
    UNIQUE (user_id, import_id, ordinal),
    FOREIGN KEY (user_id, import_id) REFERENCES resume_imports(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, bullet_id) REFERENCES resume_bullets(user_id, id) ON DELETE CASCADE
) STRICT;

CREATE INDEX resume_import_bullet_origins_by_bullet ON resume_import_bullet_origins(user_id, bullet_id);
