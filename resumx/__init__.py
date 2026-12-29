"""Resolve the implementation package from app/ for workspace commands."""

from pathlib import Path

__path__ = [str(Path(__file__).resolve().parents[1] / "app" / "resumx")]
