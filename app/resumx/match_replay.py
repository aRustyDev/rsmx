"""Save and replay completed criterion matches from captured facts and vectors."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
import hashlib
import json
import math
import sqlite3
import struct

from .migrate import immediate_transaction


FORMAT_VERSION = 1
RETRIEVAL_REVISION = "exact-cosine-v1"


@dataclass(frozen=True)
class CriterionInput:
    facts: dict
    query_vector: bytes
    experience_ids: tuple[int, ...]
    credential_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class ExperienceInput:
    facts: dict
    vector: bytes


@dataclass(frozen=True)
class MatchInputs:
    user_id: int
    job_posting_version_id: int
    embedding_profile_id: int
    as_of_date: str
    scoring_revision: str
    top_k: int
    criteria: Mapping[int, CriterionInput]
    experiences: Mapping[int, ExperienceInput]
    credentials: Mapping[int, dict] = field(default_factory=dict)
    applicant_facts: dict = field(default_factory=dict)
    scoring_settings: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RankedExperience:
    experience_id: int
    distance: float


@dataclass(frozen=True)
class Evidence:
    target_kind: str
    target_id: int
    excerpt: str


@dataclass(frozen=True)
class CriterionOutcome:
    criterion_id: int
    status: str
    score: float | None = None
    explanation: str | None = None
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class MatchOutcome:
    overall_score: float | None
    criteria: tuple[CriterionOutcome, ...]


@dataclass(frozen=True)
class ReplayResult:
    rankings: dict[int, tuple[RankedExperience, ...]]
    outcome: MatchOutcome


class ReplayUnavailable(RuntimeError):
    """The captured data or a required implementation revision is unavailable."""


class ReplayMismatch(RuntimeError):
    """A replay differs from the completed run's archived results."""


Scorer = Callable[[dict, Mapping[int, tuple[RankedExperience, ...]]], MatchOutcome]


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _input_digest(inputs_json, vectors):
    encoded = inputs_json.encode("utf-8")
    digest = hashlib.sha256()
    digest.update(struct.pack("<Q", len(encoded)))
    digest.update(encoded)
    digest.update(vectors)
    return digest.digest()


def _profile(conn, profile_id):
    cursor = conn.execute("""
        SELECT id, profile_key, model_name, model_revision, dimensions,
               query_template, document_template, recipe_revision
        FROM embedding_profiles WHERE id = ?
    """, (profile_id,))
    profile = cursor.fetchone()
    if profile is None:
        raise ValueError("The embedding profile does not exist.")
    return dict(zip((column[0] for column in cursor.description), profile))


def _capture(inputs, profile):
    try:
        valid_date = date.fromisoformat(inputs.as_of_date).isoformat() == inputs.as_of_date
    except ValueError:
        valid_date = False
    if not valid_date:
        raise ValueError("as_of_date must be a complete calendar date in YYYY-MM-DD format.")
    if type(inputs.top_k) is not int or inputs.top_k < 1:
        raise ValueError("top_k must be a positive integer.")
    if not inputs.criteria or not inputs.scoring_revision.strip():
        raise ValueError("At least one criterion and a scoring revision are required.")

    vector_width = profile["dimensions"] * 4
    vector_slots = {}

    def add_vector(vector):
        if not isinstance(vector, bytes) or len(vector) != vector_width:
            raise ValueError("Each vector must be little-endian Float32 bytes of the profile's dimension.")
        return vector_slots.setdefault(vector, len(vector_slots))

    criteria = []
    for criterion_id, criterion in sorted(inputs.criteria.items()):
        experience_ids = sorted(set(criterion.experience_ids))
        credential_ids = sorted(set(criterion.credential_ids))
        if set(experience_ids) - inputs.experiences.keys() or set(credential_ids) - inputs.credentials.keys():
            raise ValueError(f"Criterion {criterion_id} references evidence missing from the captured inputs.")
        criteria.append({
            "id": criterion_id,
            "facts": criterion.facts,
            "query_vector": add_vector(criterion.query_vector),
            "experience_ids": experience_ids,
            "credential_ids": credential_ids,
        })

    payload = {
        "format_version": FORMAT_VERSION,
        "user_id": inputs.user_id,
        "job_posting_version_id": inputs.job_posting_version_id,
        "profile": profile,
        "as_of_date": inputs.as_of_date,
        "retrieval_revision": RETRIEVAL_REVISION,
        "top_k": inputs.top_k,
        "scoring_revision": inputs.scoring_revision,
        "scoring_settings": inputs.scoring_settings,
        "applicant_facts": inputs.applicant_facts,
        "criteria": criteria,
        "experiences": [
            {"id": key, "facts": item.facts, "vector": add_vector(item.vector)}
            for key, item in sorted(inputs.experiences.items())
        ],
        "credentials": [{"id": key, "facts": facts} for key, facts in sorted(inputs.credentials.items())],
    }
    return _canonical_json(payload), b"".join(vector_slots)


def normalize_vector(vector):
    length = math.hypot(*vector)
    if not math.isfinite(length) or length == 0:
        raise ValueError("Captured vectors must be finite and nonzero.")
    return tuple(value / length for value in vector)


def rank_experiences(query, candidates):
    """Rank unit-length vectors by exact cosine distance, breaking ties by ID."""
    hits = []
    for experience_id, vector in candidates.items():
        similarity = math.fsum(a * b for a, b in zip(query, vector, strict=True))
        hits.append(RankedExperience(experience_id, 1 - min(1.0, max(-1.0, similarity))))
    return sorted(hits, key=lambda hit: (hit.distance, hit.experience_id))


def _rank_v1(payload, packed_vectors):
    vector_type = struct.Struct(f"<{payload['profile']['dimensions']}f")
    if len(packed_vectors) % vector_type.size:
        raise ValueError("A captured vector is incomplete.")
    vectors = [normalize_vector(vector) for vector in vector_type.iter_unpack(packed_vectors)]

    experiences = {item["id"]: vectors[item["vector"]] for item in payload["experiences"]}
    rankings = {}
    for criterion in payload["criteria"]:
        query = vectors[criterion["query_vector"]]
        candidates = {experience_id: experiences[experience_id] for experience_id in criterion["experience_ids"]}
        hits = rank_experiences(query, candidates)
        rankings[criterion["id"]] = tuple(hits[:payload["top_k"]])
    return rankings


def _check_outcome(outcome, criteria):
    by_id = {criterion["id"]: criterion for criterion in criteria}
    outcome_ids = {item.criterion_id for item in outcome.criteria}
    if outcome_ids != by_id.keys() or len(outcome.criteria) != len(by_id):
        raise ValueError("The scorer must return exactly one outcome per captured criterion.")
    for item in outcome.criteria:
        criterion = by_id[item.criterion_id]
        evidence_ids = {
            "experience_item": set(criterion["experience_ids"]),
            "credential": set(criterion["credential_ids"]),
        }
        for evidence in item.evidence:
            if evidence.target_id not in evidence_ids.get(evidence.target_kind, ()):
                raise ValueError(f"Criterion {item.criterion_id} cites evidence outside its captured eligibility list.")


def _score(inputs_json, vectors, scorer):
    payload = json.loads(inputs_json)
    if payload["format_version"] != FORMAT_VERSION or payload["retrieval_revision"] != RETRIEVAL_REVISION:
        raise ReplayUnavailable("This match run uses an unsupported snapshot or retrieval revision.")
    rankings = _rank_v1(payload, vectors)
    # The scorer receives its own copy of the captured facts and ranking mapping.
    outcome = scorer(json.loads(inputs_json), rankings.copy())
    _check_outcome(outcome, payload["criteria"])
    outcome = MatchOutcome(outcome.overall_score, tuple(sorted(outcome.criteria, key=lambda item: item.criterion_id)))
    archive = {
        "rankings": {key: [asdict(hit) for hit in hits] for key, hits in rankings.items()},
        "outcome": asdict(outcome),
    }
    return ReplayResult(rankings, outcome), _canonical_json(archive)


def _verify_targets(conn, payload):
    user_id = payload["user_id"]
    job_version_id = payload["job_posting_version_id"]
    if conn.execute("""
        SELECT 1 FROM job_posting_versions WHERE user_id = ? AND id = ?
    """, (user_id, job_version_id)).fetchone() is None:
        raise ValueError("The job posting version does not belong to the applicant.")

    targets = (
        ("criteria", "SELECT id FROM job_criteria WHERE user_id = ? AND job_posting_version_id = ?",
         (user_id, job_version_id)),
        ("experiences", "SELECT id FROM experience_items WHERE user_id = ?", (user_id,)),
        ("credentials", "SELECT id FROM credentials WHERE user_id = ?", (user_id,)),
    )
    for key, query, params in targets:
        owned_ids = {row[0] for row in conn.execute(query, params)}
        if any(item["id"] not in owned_ids for item in payload[key]):
            raise ValueError(f"Captured {key} include missing targets or targets outside this match scope.")


def _write_outcomes(conn, user_id, run_id, version_id, outcome):
    for item in outcome.criteria:
        conn.execute("""
            INSERT INTO criterion_matches (
                user_id, match_run_id, job_posting_version_id, criterion_id, status, score, explanation
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (user_id, run_id, version_id, item.criterion_id, item.status, item.score, item.explanation))
        conn.executemany("""
            INSERT INTO criterion_match_evidence (
                user_id, match_run_id, criterion_id, ordinal, experience_id, credential_id, evidence_excerpt
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            (
                user_id, run_id, item.criterion_id, ordinal,
                evidence.target_id if evidence.target_kind == "experience_item" else None,
                evidence.target_id if evidence.target_kind == "credential" else None,
                evidence.excerpt,
            )
            for ordinal, evidence in enumerate(item.evidence)
        ))


def save_completed_run(conn: sqlite3.Connection, inputs: MatchInputs, scorer: Scorer) -> int:
    """Score captured inputs and commit the run and its archive atomically.

    Capture all facts and eligibility lists from one consistent read before calling
    this function. The scorer must be deterministic and use only its arguments.
    Call this function with foreign keys enabled and no open transaction.
    """
    if conn.in_transaction or not conn.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise ValueError("Saving a match run requires foreign keys enabled and no open transaction.")

    profile = _profile(conn, inputs.embedding_profile_id)
    inputs_json, vectors = _capture(inputs, profile)
    payload = json.loads(inputs_json)
    _verify_targets(conn, payload)
    digest = _input_digest(inputs_json, vectors)
    result, results_json = _score(inputs_json, vectors, scorer)
    identity = (
        inputs.user_id, inputs.job_posting_version_id, inputs.embedding_profile_id,
        inputs.scoring_revision, inputs.as_of_date, digest,
    )
    with immediate_transaction(conn):
        if _profile(conn, inputs.embedding_profile_id) != profile:
            raise ValueError("The embedding profile changed while scoring. Capture the run inputs again.")
        _verify_targets(conn, payload)
        existing = conn.execute("""
            SELECT r.id, s.inputs_json, s.vectors, s.results_json
            FROM match_runs AS r
            LEFT JOIN match_run_snapshots AS s ON s.user_id = r.user_id AND s.match_run_id = r.id
            WHERE r.user_id = ? AND r.job_posting_version_id = ? AND r.embedding_profile_id = ?
              AND r.scoring_revision = ? AND r.as_of_date = ? AND r.input_sha256 = ?
        """, identity).fetchone()
        if existing is not None:
            if tuple(existing)[1:] != (inputs_json, vectors, results_json):
                raise ReplayMismatch("The existing match run has a different or missing archive.")
            return existing[0]

        run_id = conn.execute("""
            INSERT INTO match_runs (
                user_id, job_posting_version_id, embedding_profile_id, scoring_revision,
                as_of_date, input_sha256, overall_score
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (*identity, result.outcome.overall_score)).lastrowid
        _write_outcomes(conn, inputs.user_id, run_id, inputs.job_posting_version_id, result.outcome)
        conn.execute("""
            INSERT INTO match_run_snapshots (
                user_id, match_run_id, job_posting_version_id, format_version, inputs_json, vectors, results_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (inputs.user_id, run_id, inputs.job_posting_version_id, FORMAT_VERSION, inputs_json, vectors, results_json))
    return run_id


def replay_run(conn: sqlite3.Connection, user_id: int, run_id: int, scorers: Mapping[str, Scorer]) -> ReplayResult:
    """Recompute retrieval and scoring using only the owner's archived run."""
    row = conn.execute("""
        SELECT r.input_sha256, r.scoring_revision, s.format_version, s.inputs_json, s.vectors, s.results_json
        FROM match_runs AS r
        LEFT JOIN match_run_snapshots AS s ON s.user_id = r.user_id AND s.match_run_id = r.id
        WHERE r.user_id = ? AND r.id = ?
    """, (user_id, run_id)).fetchone()
    if row is None:
        raise LookupError("No such match run for this user.")
    digest, revision, format_version, inputs_json, vectors, saved_results = row
    if format_version is None:
        raise ReplayUnavailable("This match run predates replay snapshots.")
    if format_version != FORMAT_VERSION:
        raise ReplayUnavailable(f"Snapshot format {format_version} is unavailable.")
    if revision not in scorers:
        raise ReplayUnavailable(f"Scoring revision {revision} is unavailable.")
    if _input_digest(inputs_json, vectors) != digest:
        raise ReplayMismatch("Captured inputs do not match the completed run's input digest.")
    result, recomputed = _score(inputs_json, vectors, scorers[revision])
    if recomputed != saved_results:
        raise ReplayMismatch("Replayed rankings or scoring outcomes differ from the completed run.")
    return result
