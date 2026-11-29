"""Canonical filesystem locations. Every artifact Kestrel writes must live under DATA_ROOT.

The safety layer (common.safety.safe_path) refuses writes outside these directories.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env support (KEY=VALUE lines). Real environment variables take precedence."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(REPO_ROOT / ".env")

# KESTREL_DATA_ROOT lets tests run in an isolated temp directory.
DATA_ROOT = Path(os.environ.get("KESTREL_DATA_ROOT", REPO_ROOT)).resolve()

EXPERIMENTS_DIR = DATA_ROOT / "experiments"
POLICIES_DIR = DATA_ROOT / "policies"
BASELINE_DIR = POLICIES_DIR / "baseline"
CANDIDATES_DIR = POLICIES_DIR / "candidates"
TRACES_DIR = DATA_ROOT / "traces"
REPORTS_DIR = DATA_ROOT / "reports"
DB_PATH = EXPERIMENTS_DIR / "kestrel.sqlite3"
INBOX_DIR = DATA_ROOT / "inbox"
INCIDENT_INBOX = INBOX_DIR / "incidents"
PROCESSED_DIR = INBOX_DIR / "processed"

ALLOWED_WRITE_ROOTS = (EXPERIMENTS_DIR, POLICIES_DIR, TRACES_DIR, REPORTS_DIR, INBOX_DIR)


def ensure_dirs() -> None:
    for d in (EXPERIMENTS_DIR, BASELINE_DIR, CANDIDATES_DIR, TRACES_DIR, REPORTS_DIR, INCIDENT_INBOX, PROCESSED_DIR):
        d.mkdir(parents=True, exist_ok=True)
