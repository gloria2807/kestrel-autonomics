"""Kestrel backend: REST for run management, SSE for live events, WebSocket for the Playground.

Start:  python -m backend.app   (serves the built frontend at http://127.0.0.1:8000)
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psutil  # noqa: E402
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ValidationError  # noqa: E402

from common import db, paths  # noqa: E402
from common.safety import HARD_CAPS, KillSwitchEngaged, RunConfig, confine, kill_engaged, safe_path  # noqa: E402
from orchestrator import registry  # noqa: E402
from orchestrator.manager import manager  # noqa: E402
from orchestrator.sentinel import Sentinel  # noqa: E402
from orchestrator.tooltrace import tool_calls  # noqa: E402
from common.profiles import PROFILES, profile_config  # noqa: E402

sentinel = Sentinel(manager)
from simulation.env import KestrelEnv  # noqa: E402
from simulation.policy import run_episode, scene_description, write_trace  # noqa: E402
from simulation.scenario import LIMITS, Scenario, ScenarioValidationError  # noqa: E402

app = FastAPI(title="Kestrel", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(registry.RegistryError)
async def _registry_error(_req, exc: registry.RegistryError):
    return JSONResponse({"detail": str(exc)}, status_code=404 if "unknown" in str(exc) else 409)


@app.on_event("startup")
def _startup():
    paths.ensure_dirs()
    registry.ensure_baseline()
    stale = manager.recover_after_restart()
    if stale:
        print(f"[kestrel] marked interrupted runs: {stale}")
    if os.environ.get("KESTREL_SENTINEL", "1") == "1":
        sentinel.start()


@app.on_event("shutdown")
def _shutdown():
    sentinel.shutdown()


def _run_row(r: dict) -> dict:
    r = dict(r)
    r["config"] = db.loads(r.pop("config_json"))
    r["summary"] = db.loads(r.pop("summary_json"))
    return r


# ---- system / monitoring ------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"ok": True, "time": time.time()}


@app.get("/api/system")
def system():
    proc = psutil.Process(os.getpid())
    children = proc.children(recursive=True)
    vm = psutil.virtual_memory()
    orch = manager.active_orchestrator()
    train = None
    if orch and orch.train_proc and orch.train_proc.poll() is None:
        try:
            tp = psutil.Process(orch.train_proc.pid)
            kids = tp.children(recursive=True)
            train = {"pid": tp.pid, "workers": len(kids),
                     "rss_mb": round((tp.memory_info().rss + sum(k.memory_info().rss for k in kids)) / 2**20, 1)}
        except psutil.Error:
            train = None
    return {
        "cpu_percent": psutil.cpu_percent(interval=None), "cpu_count": psutil.cpu_count(),
        "ram_used_gb": round(vm.used / 2**30, 2), "ram_total_gb": round(vm.total / 2**30, 2),
        "backend_rss_mb": round(proc.memory_info().rss / 2**20, 1), "child_processes": len(children),
        "training_process": train, "gpu": None,
        "active_run": manager.active(), "stage": orch.stage if orch else None,
        "budget": orch.budget.snapshot() if orch else None,
        "kill_switch": manager.status()["kill_switch"], "hard_caps": HARD_CAPS,
        "defaults": RunConfig().model_dump(), "limits": LIMITS,
        "sentinel": sentinel.status(), "profiles": PROFILES,
        "cost": orch.cost.snapshot() if orch else None,
        "llm_mode": os.environ.get("KESTREL_LLM", "offline"),
    }


# ---- runs -----------------------------------------------------------------------------------
@app.post("/api/runs")
def start_run(cfg: dict):
    try:
        prof = cfg.pop("profile", None)
        if prof and prof != "custom":
            cfg = {**profile_config(prof), **cfg}
        cfg.setdefault("trigger", "api")
        rc = RunConfig.model_validate(cfg)
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json()))
    try:
        run_id = manager.start(rc)
    except KillSwitchEngaged as e:
        raise HTTPException(409, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return {"run_id": run_id}


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str):
    try:
        return {"run_id": manager.start(RunConfig(), resume_id=run_id)}
    except KeyError:
        raise HTTPException(404, "run not found")
    except (RuntimeError, KillSwitchEngaged) as e:
        raise HTTPException(409, str(e))


@app.get("/api/runs")
def list_runs():
    return [_run_row(r) for r in db.query("SELECT * FROM runs ORDER BY created_at DESC LIMIT 50")]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    r = db.one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not r:
        raise HTTPException(404, "run not found")
    out = _run_row(r)
    counts = db.query("SELECT kind, status, COUNT(*) n FROM experiments WHERE run_id=? GROUP BY kind, status", (run_id,))
    out["counts"] = counts
    out["boundaries"] = db.get_control(f"boundaries:{run_id}")
    jobs = db.query("SELECT * FROM training_jobs WHERE run_id=? ORDER BY attempt", (run_id,))
    for j in jobs:
        j["config"] = db.loads(j.pop("config_json"))
        j["result"] = db.loads(j.pop("result_json"))
        f = Path(j["config"]["out_dir"]) / "progress.jsonl"
        j["progress"] = [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []
    out["training"] = jobs
    out["verification"] = [v for v in (db.get_control(f"verification:{run_id}:{j['attempt']}") for j in jobs) if v]
    orch = manager.active_orchestrator()
    out["live_budget"] = orch.budget.snapshot() if orch and orch.run_id == run_id else None
    return out


@app.get("/api/runs/{run_id}/experiments")
def run_experiments(run_id: str, kind: Optional[str] = None):
    q = "SELECT * FROM experiments WHERE run_id=?" + (" AND kind LIKE ?" if kind else "") + " ORDER BY idx"
    rows = db.query(q, (run_id, kind + "%") if kind else (run_id,))
    for r in rows:
        r["scenario"] = db.loads(r.pop("scenario_json"))
        r["metrics"] = db.loads(r.pop("metrics_json"))
        r["decision"] = db.loads(r["decision"])
        if r["scenario"]:
            r["description"] = Scenario.from_dict(r["scenario"]).describe()
    return rows


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, after: int = 0, limit: int = 2000):
    return db.events_since(after, run_id, limit)


@app.get("/api/runs/{run_id}/report")
def run_report(run_id: str, format: str = "json"):
    r = db.one("SELECT report_path FROM runs WHERE id=?", (run_id,))
    if not r or not r["report_path"]:
        raise HTTPException(404, "report not available yet")
    p = Path(r["report_path"])
    if format == "md":
        return FileResponse(p.with_suffix(".md"), media_type="text/markdown")
    return JSONResponse(json.loads(p.read_text()))


@app.get("/api/runs/{run_id}/tools")
def run_tools(run_id: str, after: int = 0):
    """The run receipt: every tool call with what the agent saw, decided, called and got back."""
    return tool_calls(run_id, after)


@app.get("/api/runs/{run_id}/trace.jsonl")
def run_trace_file(run_id: str):
    p = confine(paths.TRACES_DIR / run_id / "trace.jsonl", paths.TRACES_DIR)
    if not p.is_file():
        raise HTTPException(404, "no tool trace for this run")
    return FileResponse(p, media_type="application/x-ndjson", filename=f"{run_id}_trace.jsonl")


@app.get("/api/sentinel")
def sentinel_status():
    return sentinel.status()


class IncidentReq(BaseModel):
    text: str
    mode: Optional[str] = None


@app.post("/api/incidents")
def post_incident(req: IncidentReq):
    """Submit an untrusted incident report. The Sentinel picks up queued incidents on its own."""
    from intake import service

    if len(req.text) > service.MAX_BYTES:
        raise HTTPException(413, "report too large")
    return service.submit_incident(req.text, source="api", mode=req.mode)


@app.get("/api/incidents")
def get_incidents():
    from intake import service

    return service.list_incidents()


@app.post("/api/incidents/preview")
def preview_incident(req: IncidentReq):
    """Parse without queuing (no run is started)."""
    from intake.parser import parse_incident

    return parse_incident(req.text[:200_000], req.mode).to_dict()


@app.get("/api/events")
def all_events(after: int = 0, limit: int = 500):
    return db.events_since(after, None, limit)


@app.get("/api/events/stream")
async def stream(after: int = 0):
    async def gen():
        last = after
        if last == 0:
            row = db.one("SELECT MAX(id) m FROM events")
            last = max(0, (row["m"] or 0) - 200)
        idle = 0
        while True:
            evs = db.events_since(last, None, 300)
            for e in evs:
                last = e["id"]
                yield f"id: {e['id']}\ndata: {json.dumps(e, default=str)}\n\n"
            idle = 0 if evs else idle + 1
            if idle and idle % 30 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.35)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---- kill switch ----------------------------------------------------------------------------
class KillReq(BaseModel):
    triggered_by: str = "operator (web UI)"
    reason: str = "emergency stop"


@app.post("/api/kill")
def kill(req: KillReq):
    return manager.kill(req.triggered_by[:80], req.reason[:200])


@app.post("/api/kill/reset")
def kill_reset(req: KillReq):
    try:
        return manager.reset_kill(req.triggered_by[:80])
    except RuntimeError as e:
        raise HTTPException(409, str(e))


# ---- policies / traces ----------------------------------------------------------------------
@app.get("/api/policies")
def policies():
    return {"policies": registry.list_policies(), "active": registry.current_best()}


@app.get("/api/traces/{path:path}")
def trace(path: str):
    try:
        p = confine(paths.TRACES_DIR / path, paths.TRACES_DIR)
    except PermissionError:
        raise HTTPException(403, "path outside trace directory")
    if not p.is_file() or p.suffix != ".json":
        raise HTTPException(404, "trace not found")
    return FileResponse(p, media_type="application/json")


@app.get("/api/scene")
def scene(scenario: Optional[str] = None):
    sc = Scenario.from_dict(json.loads(scenario)) if scenario else Scenario()
    return scene_description(sc.validate())


class CompareReq(BaseModel):
    scenario: dict
    policies: list[str]


@app.post("/api/compare")
def compare(req: CompareReq):
    """Run the given policies on one identical, validated scenario and return their traces."""
    if kill_engaged():
        raise HTTPException(409, "kill switch engaged")
    if not 1 <= len(req.policies) <= 3:
        raise HTTPException(422, "1-3 policies")
    try:
        sc = Scenario.from_dict(req.scenario).validate()
    except (ScenarioValidationError, TypeError) as e:
        raise HTTPException(422, str(e))
    out = []
    for v in req.policies:
        res = run_episode(registry.load_policy(v), sc, record=True)
        tp = safe_path(paths.TRACES_DIR / "compare" / f"{sc.key()}_{v}.json")
        write_trace(tp, res, sc, {"compare": True, "policy_version": v})
        db.log_event(None, "compare", f"Compare run: {v} on {sc.describe()} -> "
                     f"{'PASS' if res.metrics['passed'] else res.metrics['failure_reason']}",
                     data={"policy": v, "scenario": sc.to_dict(), "metrics": res.metrics})
        out.append({"policy": v, "metrics": res.metrics,
                    "trace": str(tp.relative_to(paths.TRACES_DIR)).replace("\\", "/")})
    return {"scenario": sc.to_dict(), "description": sc.describe(), "results": out}


# ---- playground (live, real-time physics over WebSocket) -------------------------------------
@app.websocket("/ws/playground")
async def playground(ws: WebSocket):
    await ws.accept()
    env: Optional[KestrelEnv] = None
    policy = None
    obs = None
    running = False
    speed = 1.0
    frame_dt = 0.04  # 25 Hz frames, 2 control steps each

    async def send_scene(sc: Scenario):
        await ws.send_json({"type": "scene", "scene": scene_description(sc), "scenario": sc.to_dict(),
                            "description": sc.describe()})

    try:
        while True:
            # Drain all pending commands without blocking the physics loop.
            while True:
                try:
                    msg = await asyncio.wait_for(ws.receive_json(), timeout=0.001 if running else 0.5)
                except asyncio.TimeoutError:
                    break
                cmd = msg.get("cmd")
                try:
                    if cmd == "start":
                        if kill_engaged():
                            await ws.send_json({"type": "error", "message": "kill switch engaged"})
                            continue
                        sc = Scenario.from_dict({**msg.get("scenario", {}), "duration_s": 15.0, "label": "playground"})
                        sc.validate()
                        policy = registry.load_policy(msg.get("policy", registry.BASELINE_VERSION))
                        env = KestrelEnv(scenario=sc, terminate_on_fall=False, post_fall_s=3.0)
                        obs, _ = env.reset()
                        speed = float(min(max(msg.get("speed", 1.0), 0.1), 4.0))
                        await send_scene(sc)
                        running = True
                        db.log_event(None, "playground", f"Playground started: {policy.version} on {sc.describe()}")
                    elif cmd == "push" and env is not None:
                        env.apply_live_push(float(msg["magnitude_n"]), float(msg["direction_deg"]),
                                            float(msg.get("duration_s", 0.15)))
                        db.log_event(None, "playground", f"Playground push {msg['magnitude_n']}N @ {msg['direction_deg']}deg")
                    elif cmd == "stop":
                        running = False
                    elif cmd == "speed":
                        speed = float(min(max(msg.get("speed", 1.0), 0.1), 4.0))
                except (ScenarioValidationError, ValueError, KeyError, TypeError) as e:
                    await ws.send_json({"type": "error", "message": str(e)})
            if not running or env is None:
                continue
            if kill_engaged():
                running = False
                await ws.send_json({"type": "stopped", "reason": "kill switch engaged"})
                continue
            t0 = time.time()
            done = False
            for _ in range(2):
                obs, _, term, trunc, _ = env.step(policy.act(obs))
                if term or trunc:
                    done = True
                    break
            d = env.data
            import numpy as np
            pose = np.concatenate([d.xpos, d.xquat], axis=1)[1:]
            up = float(d.xmat[env.torso][8])
            await ws.send_json({"type": "frame", "t": round(float(d.time), 3),
                                "pose": [round(float(v), 4) for v in pose.ravel()],
                                "tilt": round(math.degrees(math.acos(max(-1, min(1, up)))), 2),
                                "height": round(float(d.qpos[2]), 3), "x": round(float(d.qpos[0]), 3),
                                "vx": round(float(d.qvel[0]), 3), "fell": env.monitor.fell,
                                "push": [round(float(v), 1) for v in env._push_force()[:2]]})
            if done:
                running = False
                await ws.send_json({"type": "done", "metrics": env.summary()})
            await asyncio.sleep(max(0.0, frame_dt / speed - (time.time() - t0)))
    except WebSocketDisconnect:
        return


# ---- static frontend ------------------------------------------------------------------------
DIST = paths.REPO_ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full:path}")
    def spa(full: str):
        if full.startswith("api/") or full.startswith("ws/"):
            raise HTTPException(404, "not found")
        f = DIST / full
        if full and not f.resolve().is_relative_to(DIST.resolve()):
            raise HTTPException(404, "not found")
        if full and f.is_file():
            return FileResponse(f)
        # index.html must not be cached, or a rebuilt UI (new hashed bundle names) would not be picked up.
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


def main():
    import uvicorn

    host = os.environ.get("KESTREL_HOST", "127.0.0.1")
    port = int(os.environ.get("KESTREL_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
