"""Kestrel command-line interface (headless; no browser or server required).

  python kestrel.py autopilot [--quick] [--experiments N] [--steps N]
  python kestrel.py break [--experiments N]
  python kestrel.py status | runs | report <run_id> | events <run_id>
  python kestrel.py kill [--reason ...] | reset-kill
  python kestrel.py resume <run_id>
  python kestrel.py serve
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import db, paths  # noqa: E402
from common.safety import RunConfig, kill_state  # noqa: E402



def _follow(run_id: str, mgr) -> None:
    last = 0
    while True:
        for e in db.events_since(last, run_id):
            last = e["id"]
            if e["type"] in ("experiment_started",):
                continue
            ts = time.strftime("%H:%M:%S", time.localtime(e["ts"]))
            print(f"{ts} [{e['stage'] or '-':12}] {e['level'][:4].upper():4} {e['message']}", flush=True)
        if not mgr.active():
            for e in db.events_since(last, run_id):
                print(f"[{e['stage']}] {e['message']}")
            break
        time.sleep(0.5)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kestrel")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("autopilot", "break"):
        p = sub.add_parser(name)
        p.add_argument("--quick", action="store_true", help="same as --profile quick")
        p.add_argument("--profile", choices=["default", "quick", "demo"], default=None,
                       help="demo: <3 min run sized for a video; quick: ~5 min; default: full run")
        p.add_argument("--chaos", type=float, default=0.0, help="fault-injection rate (0-0.5) to demo self-healing")
        p.add_argument("--experiments", type=int)
        p.add_argument("--steps", type=int, help="PPO timesteps per training attempt")
        p.add_argument("--attempts", type=int)
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--n-envs", type=int)
    sub.add_parser("status")
    sub.add_parser("runs")
    p = sub.add_parser("report"); p.add_argument("run_id")
    p = sub.add_parser("events"); p.add_argument("run_id")
    p = sub.add_parser("kill"); p.add_argument("--reason", default="CLI emergency stop")
    sub.add_parser("reset-kill")
    p = sub.add_parser("resume"); p.add_argument("run_id")
    sub.add_parser("serve")
    p = sub.add_parser("sentinel", help="run the always-on autonomous loop headless (no server, no UI)")
    p.add_argument("--interval-min", type=int, default=None)
    p.add_argument("--max-cycles", type=int, default=None)
    p.add_argument("--profile", choices=["default", "quick", "demo"], default=None)
    p.add_argument("--hours", type=float, default=0, help="stop after this many hours (0 = forever)")
    p = sub.add_parser("incident", help="parse an incident report and queue it for the Sentinel")
    p.add_argument("file")
    p.add_argument("--mode", choices=["offline", "anthropic"], default=None)
    p.add_argument("--preview", action="store_true", help="parse only; do not queue")
    p = sub.add_parser("replay", help="re-execute a run's recorded experiments and diff the outcomes")
    p.add_argument("run_id")
    p.add_argument("--limit", type=int, default=None)
    p = sub.add_parser("trace", help="print a run's tool-call trace (saw / decided / tool / result)")
    p.add_argument("run_id")
    a = ap.parse_args(argv)

    paths.ensure_dirs()
    from orchestrator import registry
    from orchestrator.manager import manager

    if a.cmd in ("autopilot", "break"):
        registry.ensure_baseline()
        manager.recover_after_restart()
        from common.profiles import profile_config
        cfg = profile_config(a.profile or ("quick" if a.quick else "default"))
        cfg.update(mode=a.cmd, seed=a.seed, trigger="cli", chaos_rate=a.chaos)
        for k, v in (("max_experiments", a.experiments), ("training_timesteps", a.steps),
                     ("max_training_attempts", a.attempts), ("n_envs", a.n_envs)):
            if v is not None:
                cfg[k] = v
        rc = RunConfig.model_validate(cfg)
        run_id = manager.start(rc)
        print(f"Started {a.cmd} run {run_id} with config {rc.model_dump_json()}")
        try:
            _follow(run_id, manager)
        except KeyboardInterrupt:
            print("Ctrl-C: engaging kill switch")
            manager.kill("CLI operator (Ctrl-C)", "keyboard interrupt")
            manager.wait(60)
        r = db.one("SELECT status, report_path FROM runs WHERE id=?", (run_id,))
        print(f"\nRun {run_id}: {r['status']}\nReport: {r['report_path']}")
        return 0 if r["status"] == "completed" else 1
    if a.cmd == "status":
        print(json.dumps({"kill_switch": kill_state(),
                          "latest_runs": db.query("SELECT id, mode, status, stage FROM runs ORDER BY created_at DESC LIMIT 5")},
                         indent=2))
    elif a.cmd == "runs":
        for r in db.query("SELECT id, mode, status, stage, created_at FROM runs ORDER BY created_at DESC"):
            print(f"{r['id']}  {r['mode']:9} {r['status']:16} {time.ctime(r['created_at'])}")
    elif a.cmd == "report":
        r = db.one("SELECT report_path FROM runs WHERE id=?", (a.run_id,))
        print(Path(r["report_path"]).with_suffix(".md").read_text() if r and r["report_path"] else "no report")
    elif a.cmd == "events":
        for e in db.events_since(0, a.run_id, 100000):
            print(f"{time.strftime('%H:%M:%S', time.localtime(e['ts']))} [{e['stage']}] {e['type']}: {e['message']}")
    elif a.cmd == "kill":
        from common.safety import engage_kill
        print(engage_kill("CLI operator", a.reason))
    elif a.cmd == "reset-kill":
        from common.safety import reset_kill
        print(reset_kill("CLI operator"))
    elif a.cmd == "resume":
        registry.ensure_baseline()
        manager.recover_after_restart()
        run_id = manager.start(RunConfig(), resume_id=a.run_id)
        _follow(run_id, manager)
    elif a.cmd == "sentinel":
        from orchestrator.sentinel import Sentinel
        registry.ensure_baseline()
        manager.recover_after_restart()
        s = Sentinel(manager, interval_min=a.interval_min, max_cycles_per_day=a.max_cycles,
                     schedule_profile=a.profile, incident_profile=a.profile)
        s.start()
        print(f"Sentinel running headless: {s.status()}  (Ctrl-C engages the kill switch and exits)")
        end = time.time() + a.hours * 3600 if a.hours else None
        last = 0
        try:
            while end is None or time.time() < end:
                for e in db.events_since(last, None):
                    last = e["id"]
                    if e["type"] not in ("experiment_started", "training_progress", "verification_progress"):
                        print(f"{time.strftime('%H:%M:%S', time.localtime(e['ts']))} {e['type']}: {e['message']}", flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            print("Ctrl-C: engaging kill switch")
            manager.kill("CLI operator (Ctrl-C)", "sentinel stopped")
        s.shutdown()
        manager.wait(60)
    elif a.cmd == "incident":
        from intake import service
        from intake.parser import parse_incident
        raw = Path(a.file).read_bytes()
        res = parse_incident(raw, a.mode).to_dict() if a.preview else service.submit_incident(raw, "cli", Path(a.file).name, a.mode)
        print(json.dumps({k: res.get(k) for k in ("incident_id", "status", "focus", "injections", "rejected",
                                                  "conflicts", "warnings", "llm")}, indent=2, default=str))
    elif a.cmd == "replay":
        from orchestrator.replay import replay_run
        out = replay_run(a.run_id, a.limit)
        print(f"{out['identical']}/{out['replayed']} experiments reproduced identically in {out['seconds']}s "
              f"({out['mismatches']} mismatches). Details: {out['path']}")
        return 0 if not out["mismatches"] else 1
    elif a.cmd == "trace":
        from orchestrator.tooltrace import tool_calls
        for t in tool_calls(a.run_id):
            print(f"#{t['step']:>3} [{t['stage']:12}] {t['tool']:26} {t['status']:9} {t['duration_s']:7.2f}s  "
                  f"decided: {(t['decided'] or '')[:90]}")
    elif a.cmd == "serve":
        from backend.app import main as serve
        serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
