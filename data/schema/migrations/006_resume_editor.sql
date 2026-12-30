CREATE TABLE user_contact_details (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    website TEXT NOT NULL DEFAULT ''
) STRICT;

CREATE TABLE resume_version_details (
    user_id INTEGER NOT NULL,
    resume_version_id INTEGER NOT NULL,
    profile TEXT NOT NULL CHECK (profile IN ('general', 'targeted', 'academic')),
    about_me TEXT NOT NULL,
    summary TEXT NOT NULL,
    professional_history TEXT NOT NULL,
    educational_history TEXT NOT NULL,
    skills TEXT NOT NULL,
    creation_token TEXT,
    PRIMARY KEY (user_id, resume_version_id),
    UNIQUE (user_id, creation_token),
    FOREIGN KEY (user_id, resume_version_id) REFERENCES resume_versions(user_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
