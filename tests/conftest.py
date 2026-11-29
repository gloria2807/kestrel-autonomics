"""Tests run against an isolated data root so they never touch real runs, policies or traces."""
import os
import sys
import tempfile
from pathlib import Path

_ROOT = Path(tempfile.mkdtemp(prefix="kestrel_test_"))
os.environ["KESTREL_DATA_ROOT"] = str(_ROOT)
os.environ["KESTREL_SENTINEL"] = "0"  # tests drive the Sentinel explicitly
os.environ["KESTREL_LLM"] = "offline"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from common import db, paths  # noqa: E402

paths.ensure_dirs()


def pytest_sessionfinish(session, exitstatus):
    """Remove this session's isolated data root (traces, checkpoints, sqlite)."""
    import shutil

    db.reset_connections()
    shutil.rmtree(_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_kill_switch():
    from common.safety import kill_flag_path

    db.set_control("kill_switch", {"engaged": False})
    if kill_flag_path().exists():
        kill_flag_path().unlink()
    yield


@pytest.fixture
def data_root():
    return _ROOT
