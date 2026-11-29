"""Static hygiene checks on the source tree (a corrupted regex once hid a parser bug)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRS = ["common", "simulation", "training", "orchestrator", "intake", "backend", "scripts", "tests"]


def _py_files():
    for d in DIRS:
        yield from (ROOT / d).rglob("*.py")
    yield ROOT / "kestrel.py"


def test_no_control_characters_in_source():
    bad = []
    for f in _py_files():
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if any(ord(c) < 32 and c not in "\t" for c in line):
                bad.append(f"{f.relative_to(ROOT)}:{i}")
    assert not bad, f"control characters in source: {bad}"


def test_no_control_characters_in_docs():
    docs = list(ROOT.glob("*.md")) + list((ROOT / "docs").glob("*.md")) + list((ROOT / "trap_pack").glob("*.md"))
    docs += [ROOT / ".env.example", ROOT / ".agentware.toml"]
    bad = [f"{f.relative_to(ROOT)}:{i}" for f in docs if f.exists()
           for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
           if any(ord(c) < 32 and c not in "\t" for c in line)]
    assert not bad, f"control characters in docs: {bad}"


def test_no_secrets_committed():
    import re
    pat = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}")
    hits = [str(f.relative_to(ROOT)) for f in _py_files() if pat.search(f.read_text(encoding="utf-8"))]
    assert not hits, f"possible secrets in: {hits}"
