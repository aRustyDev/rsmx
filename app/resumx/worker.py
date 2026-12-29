"""Manage local embedding workers for the MCP server."""

from pathlib import Path
import subprocess
import sys

from .paths import ROOT


def start_worker(path, *, job_version_id=None):
    """Start an independent worker. SQLite queue claims coordinate workers."""
    args = [sys.executable, "-m", "resumx.worker", str(Path(path).resolve())]
    if job_version_id is not None:
        args.extend(["--job-version", str(job_version_id)])
    return subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True, cwd=ROOT,
    )


def index_single_posting(path, job_version_id, timeout=20):
    """Attempt the posting's queue synchronously, then leave the worker running."""
    worker = start_worker(path, job_version_id=job_version_id)
    try:
        worker.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pass
    return worker


def queue_status(conn, user_id, job_version_id=None):
    """Return pending and failed queue totals for an owner and optional posting."""
    row = conn.execute("""
        SELECT count(*) AS total,
               coalesce(sum(q.last_error IS NOT NULL), 0) AS failed
        FROM embedding_queue q
        LEFT JOIN job_criteria j ON j.id = q.job_criterion_id AND j.user_id = q.user_id
        WHERE q.user_id = ? AND (? IS NULL OR j.job_posting_version_id = ?)
    """, (user_id, job_version_id, job_version_id)).fetchone()
    return {"pending": row["total"] - row["failed"], "failed": row["failed"]}


def main():
    import argparse
    from .__main__ import process_pending

    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--job-version", type=int)
    args = parser.parse_args()
    try:
        process_pending(args.database, job_version_id=args.job_version)
    except Exception:
        # The queue retains a source-free error and can be retried on the next request.
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
