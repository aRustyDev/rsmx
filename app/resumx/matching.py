"""Create and retrieve evidence-backed reports from the local workspace."""

from contextlib import closing
from datetime import date
import hashlib
import json

from .match_replay import CriterionInput, CriterionOutcome, Evidence, ExperienceInput, MatchInputs, MatchOutcome, save_completed_run
from .migrate import PROFILE_KEY, connect


SCORING_REVISION = "conservative-v1"


def _normalized(value):
    return " ".join((value or "").casefold().split())


def _credential_matches(criterion, credential, as_of_date):
    if not criterion.get("credential_kind") or not criterion.get("credential_key"):
        return False
    if credential["kind"] != criterion["credential_kind"] or credential["status"] != "earned":
        return False
    if _normalized(credential["credential_key"] or credential["name"]) != _normalized(criterion["credential_key"]):
        return False
    if criterion["credential_issuer_id"] is not None and criterion["credential_issuer_id"] != credential["issuer_organization_id"]:
        return False
    for field in ("issued_on", "expires_on"):
        value = credential[field]
        if value:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    return False
            except ValueError:
                return False
            if (field == "issued_on" and value > as_of_date) or (field == "expires_on" and value < as_of_date):
                return False
    return True


def _score(payload, rankings):
    experiences = {item["id"]: item["facts"] for item in payload["experiences"]}
    credentials = {item["id"]: item["facts"] for item in payload["credentials"]}
    outcomes = []
    for item in payload["criteria"]:
        facts = item["facts"]
        evidence = ()
        if facts["kind"] == "credential":
            matches = [(key, credentials[key]) for key in item["credential_ids"] if _credential_matches(facts, credentials[key], payload["as_of_date"])]
            if matches:
                key, credential = matches[0]
                status, explanation = "supported", "A confirmed earned credential matches this requirement."
                evidence = (Evidence("credential", key, credential["name"]),)
            elif not credentials:
                status, explanation = "no_evidence", "No confirmed credentials are available."
            else:
                status, explanation = "unknown", "No confirmed credential establishes this requirement."
        elif facts["min_experience_months"] is not None:
            status, explanation = "unknown", "The required duration needs review."
        else:
            exact = [key for key in item["experience_ids"] if _normalized(experiences[key]["content"]) == _normalized(facts["content"])]
            if exact:
                key = exact[0]
                status, explanation = "supported", "A confirmed experience statement matches this criterion."
                evidence = (Evidence("experience_item", key, experiences[key]["content"]),)
            elif not experiences:
                status, explanation = "no_evidence", "No confirmed experience is available."
            else:
                status, explanation = "unknown", "Review the suggested experience against this criterion."
        outcomes.append(CriterionOutcome(item["id"], status, explanation=explanation, evidence=evidence))
    return MatchOutcome(None, tuple(outcomes))


def _current_vector(conn, owner, profile, target_kind, target_id, role, content):
    rendered = profile[f"{role}_template"].format(text=content)
    digest = hashlib.sha256(rendered.encode("utf-8")).digest()
    row = conn.execute("""
        SELECT v.embedding FROM embedding_inputs i
        JOIN embedding_vectors_768 v ON v.input_id = i.id
        WHERE i.user_id = ? AND i.profile_id = ? AND i.encoding_role = ?
          AND i.target_kind = ? AND i.target_id = ? AND i.input_sha256 = ?
    """, (owner, profile["id"], role, target_kind, target_id, digest)).fetchone()
    return row[0] if row else None


def run_job_match(path, user_id, job_version_id, as_of_date=None):
    """Capture consistent inputs and save a deterministic, replayable match."""
    as_of_date = as_of_date or date.today().isoformat()
    try:
        if date.fromisoformat(as_of_date).isoformat() != as_of_date:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("as_of_date must be a complete calendar date in YYYY-MM-DD format.") from None
    with closing(connect(path)) as conn:
        conn.execute("BEGIN")
        job = conn.execute("SELECT id, title, version_no FROM job_posting_versions WHERE user_id=? AND id=?", (user_id, job_version_id)).fetchone()
        if job is None:
            raise LookupError("No such job version for this user.")
        profile = conn.execute("SELECT * FROM embedding_profiles WHERE profile_key=?", (PROFILE_KEY,)).fetchone()
        if profile is None:
            raise RuntimeError("Default embedding profile is missing.")
        criteria = [dict(row) for row in conn.execute("SELECT * FROM job_criteria WHERE user_id=? AND job_posting_version_id=? ORDER BY ordinal", (user_id, job_version_id))]
        if not criteria:
            raise ValueError("The job version has no criteria to match.")
        experiences = [dict(row) for row in conn.execute("SELECT * FROM experience_items WHERE user_id=? AND confirmed_at IS NOT NULL ORDER BY id", (user_id,))]
        credentials = [dict(row) for row in conn.execute("SELECT * FROM credentials WHERE user_id=? AND confirmed_at IS NOT NULL ORDER BY id", (user_id,))]
        query_vectors = {item["id"]: _current_vector(conn, user_id, profile, "job_criterion", item["id"], "query", item["content"]) for item in criteria}
        doc_vectors = {item["id"]: _current_vector(conn, user_id, profile, "experience_item", item["id"], "document", item["content"]) for item in experiences}
        pending_criteria = sum(vector is None for vector in query_vectors.values())
        pending_experiences = sum(vector is None for vector in doc_vectors.values())
        if pending_criteria or pending_experiences:
            failed = conn.execute("""
                SELECT count(*) FROM embedding_queue q
                LEFT JOIN job_criteria j ON j.user_id = q.user_id AND j.id = q.job_criterion_id
                LEFT JOIN experience_items e ON e.user_id = q.user_id AND e.id = q.experience_id
                WHERE q.user_id = ? AND q.last_error IS NOT NULL
                  AND (j.job_posting_version_id = ? OR e.confirmed_at IS NOT NULL)
            """, (user_id, job_version_id)).fetchone()[0]
            message = "Indexing is pending. Retry this match when indexing completes."
            if failed:
                message = "Some embeddings failed. Check that Ollama and the configured model are available, then retry."
            return {"status": "indexing_pending", "job_version_id": job_version_id,
                    "pending_criteria": pending_criteria, "pending_experiences": pending_experiences,
                    "failed": failed, "message": message}
        experience_ids = tuple(doc_vectors)
        credential_ids = tuple(item["id"] for item in credentials)
        inputs = MatchInputs(
            user_id=user_id, job_posting_version_id=job_version_id, embedding_profile_id=profile["id"],
            as_of_date=as_of_date, scoring_revision=SCORING_REVISION, top_k=3,
            criteria={item["id"]: CriterionInput(item, query_vectors[item["id"]], experience_ids, credential_ids) for item in criteria},
            experiences={item["id"]: ExperienceInput(item, doc_vectors[item["id"]]) for item in experiences},
            credentials={item["id"]: item for item in credentials},
            applicant_facts={"job_title": job["title"], "version_no": job["version_no"]},
        )
        conn.rollback()
        run_id = save_completed_run(conn, inputs, _score)
    return get_match_report(path, user_id, run_id)


def get_match_report(path, user_id, run_id):
    """Read the immutable captured results without requiring a model or scorer."""
    with closing(connect(path)) as conn:
        row = conn.execute("""
            SELECT r.job_posting_version_id, r.as_of_date, r.created_at,
                   s.inputs_json, s.results_json
            FROM match_runs r LEFT JOIN match_run_snapshots s
              ON s.user_id=r.user_id AND s.match_run_id=r.id
            WHERE r.user_id=? AND r.id=?
        """, (user_id, run_id)).fetchone()
        if row is None:
            raise LookupError("No such match run for this user.")
        if row["inputs_json"] is None:
            raise ValueError("This match run has no captured report.")
        inputs, results = json.loads(row["inputs_json"]), json.loads(row["results_json"])
        experiences = {item["id"]: item["facts"] for item in inputs["experiences"]}
        outcomes = {item["criterion_id"]: item for item in results["outcome"]["criteria"]}
        rows = []
        for criterion in sorted(inputs["criteria"], key=lambda item: item["facts"]["ordinal"]):
            key = criterion["id"]
            outcome = outcomes[key]
            rows.append({
                "criterion_id": key, "kind": criterion["facts"]["kind"],
                "priority": criterion["facts"]["priority"], "content": criterion["facts"]["content"],
                "status": outcome["status"], "explanation": outcome["explanation"],
                "evidence": outcome["evidence"],
                "candidates": [dict(hit, content=experiences[hit["experience_id"]]["content"])
                               for hit in results["rankings"].get(str(key), [])],
            })
        return {
            "status": "completed", "match_run_id": run_id,
            "job_version_id": row["job_posting_version_id"], "job_title": inputs["applicant_facts"].get("job_title"),
            "version_no": inputs["applicant_facts"].get("version_no"), "as_of_date": row["as_of_date"],
            "created_at": row["created_at"], "embedding_profile": inputs["profile"]["profile_key"],
            "criteria": rows,
        }
