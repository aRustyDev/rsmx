CREATE INDEX IF NOT EXISTS job_posting_versions_by_source
    ON job_posting_versions(user_id, source_document_id);
CREATE INDEX IF NOT EXISTS criterion_match_evidence_by_experience
    ON criterion_match_evidence(user_id, experience_id)
    WHERE experience_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS criterion_match_evidence_by_credential
    ON criterion_match_evidence(user_id, credential_id)
    WHERE credential_id IS NOT NULL;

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
) ON CONFLICT(profile_key) DO NOTHING;
