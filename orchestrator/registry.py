"""Policy registry: immutable baseline, separately stored candidates, gated promotion."""
from __future__ import annotations

import json
import os
import stat
import time
from pathlib import Path
from typing import Optional

from common import db, paths
from common.safety import safe_path
from simulation.gait import TrotCPG
from simulation.policy import BaselinePolicy, Policy, PPOResidualPolicy, file_sha256

BASELINE_VERSION = "baseline-cpg-v1"


class RegistryError(RuntimeError):
    pass


def baseline_file() -> Path:
    return paths.BASELINE_DIR / f"{BASELINE_VERSION}.json"


def ensure_baseline() -> dict:
    """Create the baseline policy file once; afterwards only verify it. Never overwrites."""
    paths.ensure_dirs()
    f = baseline_file()
    row = db.one("SELECT * FROM policies WHERE version=?", (BASELINE_VERSION,))
    if not f.exists():
        if row:
            raise RegistryError("baseline policy file is missing but registered; refusing to recreate silently")
        spec = {"version": BASELINE_VERSION, "type": "cpg_trot_open_loop", "residual": "zero",
                "cpg": TrotCPG().params(),
                "description": "Open-loop diagonal trot CPG with joint position servos. No attitude feedback."}
        safe_path(f).write_text(json.dumps(spec, indent=2))
        os.chmod(f, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)  # read-only on disk
    sha = file_sha256(f)
    if row is None:
        db.execute("INSERT INTO policies(version, kind, path, sha256, parent, run_id, created_at, status) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (BASELINE_VERSION, "baseline", str(f), sha, None, None, time.time(), "immutable"))
        db.log_event(None, "baseline_registered", f"Baseline policy {BASELINE_VERSION} registered (sha256 {sha[:12]})",
                     data={"sha256": sha, "path": str(f)})
        row = db.one("SELECT * FROM policies WHERE version=?", (BASELINE_VERSION,))
    elif row["sha256"] != sha:
        raise RegistryError(f"baseline integrity check failed: sha256 {sha[:12]} != registered {row['sha256'][:12]}")
    return row


def load_policy(version: str) -> Policy:
    row = db.one("SELECT * FROM policies WHERE version=?", (version,))
    if not row:
        raise RegistryError(f"unknown policy version {version}")
    if file_sha256(Path(row["path"])) != row["sha256"]:
        raise RegistryError(f"integrity check failed for {version}")
    if row["kind"] == "baseline":
        return BaselinePolicy(version)
    return PPOResidualPolicy(Path(row["path"]), version)


def register_candidate(version: str, model_path: Path, run_id: str, parent: str, training: dict) -> dict:
    model_path = safe_path(model_path)
    if version == BASELINE_VERSION or db.one("SELECT 1 FROM policies WHERE version=?", (version,)):
        raise RegistryError(f"policy version {version} already exists; versions are write-once")
    sha = file_sha256(model_path)
    db.execute("INSERT INTO policies(version, kind, path, sha256, parent, run_id, created_at, status, training_json) "
               "VALUES (?,?,?,?,?,?,?,?,?)",
               (version, "candidate", str(model_path), sha, parent, run_id, time.time(), "unverified",
                db.dumps(training)))
    return db.one("SELECT * FROM policies WHERE version=?", (version,))


def record_verification(version: str, verification: dict) -> None:
    status = "verified" if verification.get("passed") else "rejected"
    db.execute("UPDATE policies SET status=?, verification_json=? WHERE version=? AND kind='candidate'",
               (status, db.dumps(verification), version))


def promote(version: str, run_id: str) -> dict:
    """Promote a candidate to 'current best'. Only a candidate with a passing verification can be promoted.
    The baseline file and registry row are never modified."""
    row = db.one("SELECT * FROM policies WHERE version=?", (version,))
    if not row or row["kind"] != "candidate":
        raise RegistryError("only candidates can be promoted")
    ver = db.loads(row["verification_json"])
    if row["status"] != "verified" or not ver or not ver.get("passed"):
        raise RegistryError(f"refusing to promote unverified candidate {version}")
    if file_sha256(Path(row["path"])) != row["sha256"]:
        raise RegistryError("candidate checkpoint changed after verification; refusing to promote")
    db.execute("UPDATE policies SET status='promoted' WHERE version=?", (version,))
    pointer = {"version": version, "sha256": row["sha256"], "path": row["path"], "run_id": run_id,
               "promoted_at": time.time(), "baseline_preserved": BASELINE_VERSION}
    safe_path(paths.POLICIES_DIR / "promoted.json").write_text(json.dumps(pointer, indent=2))
    return pointer


def current_best() -> str:
    row = db.one("SELECT version FROM policies WHERE status='promoted' ORDER BY created_at DESC LIMIT 1")
    return row["version"] if row else BASELINE_VERSION


def list_policies() -> list[dict]:
    rows = db.query("SELECT * FROM policies ORDER BY created_at")
    for r in rows:
        r["training"] = db.loads(r.pop("training_json"))
        v = db.loads(r.pop("verification_json"))
        r["verification_passed"] = v.get("passed") if v else None
    return rows


def candidate_dir(run_id: str, version: str) -> Path:
    d = safe_path(paths.CANDIDATES_DIR / run_id / version)
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_policy(version: str) -> Optional[dict]:
    return db.one("SELECT * FROM policies WHERE version=?", (version,))
