"""Locations shared by the local application and workspace tooling."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
SCHEMA_DIR = DATA_DIR / "schema"
DIAGRAMS_DIR = ROOT / "docs" / "diagrams"
PUBLIC_DIR = ROOT / "public"


def workspace_database(data_dir=DATA_DIR):
    database = data_dir / "sqlite.db"
    legacy = data_dir / "resumx.sqlite3"
    if not database.exists() and legacy.exists():
        return legacy
    return database
