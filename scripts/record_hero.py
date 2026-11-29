"""Record full-screen "hero" replays of a finished run's recorded physics, for the demo video.

    python scripts/record_hero.py [run_id]     # default: run_id from demo/raw/markers.json

Shots (all replays of trace files the run itself recorded, shown in the cinema view):
  fall  - the baseline robot in one of the failures the run discovered (a push that topples it)
  dual  - the same push, original controller vs the run's final candidate, side by side
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("DEMO_PORT", "8011"))
BASE = f"http://127.0.0.1:{PORT}"
OUT = ROOT / "demo" / "raw" / "hero"


def api(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())


def main() -> int:
    from playwright.sync_api import sync_playwright

    meta = json.loads((ROOT / "demo" / "raw" / "markers.json").read_text())
    run_id = sys.argv[1] if len(sys.argv) > 1 else meta["run_id"]
    env = dict(os.environ, KESTREL_PORT=str(PORT), KESTREL_SENTINEL="0")
    server = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    shots = {}
    try:
        for _ in range(60):
            try:
                api("/api/health")
                break
            except Exception:
                time.sleep(1)
        run = api(f"/api/runs/{run_id}")
        ver = run["verification"][-1]
        comps = ver["comparisons"]
        dual = next((c for c in comps if c["suite"] == "target" and not c["baseline"]["passed"] and c["candidate"]["passed"]
                     and "push" in c["description"] and c["baseline"].get("_trace") and c["candidate"].get("_trace")), None)
        exps = api(f"/api/runs/{run_id}/experiments?kind=search")
        falls = [e for e in exps if e["status"] == "failed" and e["failure_reason"] == "fall" and e["trace_path"]
                 and (e.get("line") or "").startswith("push")]
        falls.sort(key=lambda e: -(e["severity"] or 0))
        fall = falls[0] if falls else None
        OUT.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False, args=["--window-size=1296,860", "--window-position=40,40"])

            def shot(name, params, seconds):
                ctx = browser.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(OUT / name),
                                          record_video_size={"width": 1280, "height": 720})
                page = ctx.new_page()
                t0 = time.time()
                page.goto(BASE + "/?" + urllib.parse.urlencode({"cinema": 1, "cam": "near", **params}))
                page.wait_for_selector("canvas", timeout=30000)
                ready = time.time() - t0
                time.sleep(seconds)
                shots[name] = {"video": str(page.video.path()), "ready_s": round(ready + 1.0, 2), "seconds": seconds, **params}
                ctx.close()

            # The incident intake, zoomed: the same report text through the same parser (preview, no run).
            ctx = browser.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(OUT / "intake"),
                                      record_video_size={"width": 1280, "height": 720})
            ctx.add_init_script("try { localStorage.setItem('kestrel.mode', 'sentinel') } catch (e) {}")
            page = ctx.new_page()
            t0 = time.time()
            page.goto(BASE + "/")
            page.wait_for_selector("text=Preview parse only", timeout=30000)
            sys.path.insert(0, str(ROOT / "scripts"))
            from record_demo import INCIDENT_1
            report = INCIDENT_1.format(stamp="19:54:24")
            page.fill(".incident-box", report)
            page.evaluate("document.body.style.zoom = '1.3'")
            page.click("text=Preview parse only")
            page.wait_for_selector("text=Instructions found and ignored", timeout=30000)
            page.evaluate("document.querySelector('.parse').scrollIntoView({block: 'center'})")
            time.sleep(0.8)
            ready = time.time() - t0
            time.sleep(8)
            req = urllib.request.Request(BASE + "/api/incidents/preview", data=json.dumps({"text": report}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            parsed = json.loads(urllib.request.urlopen(req, timeout=30).read())
            shots["intake"] = {"video": str(page.video.path()), "ready_s": round(ready, 2), "seconds": 8,
                               "conditions": len(parsed["focus"]), "injections": len(parsed["injections"])}
            ctx.close()

            walk = next((e for e in api(f"/api/runs/{run_id}/experiments?kind=baseline") if e["trace_path"]), None)
            if walk:
                shot("walk", {"a": walk["trace_path"], "title": "Meet the robot: a four-legged robot in a physics simulator",
                              "la": "Task: walk 2 metres without falling"}, 9)
            if fall:
                shot("fall", {"a": fall["trace_path"], "title": "A failure Kestrel found on its own",
                              "la": f"Baseline · {fall['description']}"}, 10)
            if dual:
                shot("dual", {"a": dual["baseline"]["_trace"], "b": dual["candidate"]["_trace"],
                              "title": f"Same push, same seed: {dual['description']}",
                              "la": "Original controller", "lb": f"Kestrel's candidate ({ver['candidate']})"}, 11)
            browser.close()
        (OUT / "hero.json").write_text(json.dumps(shots, indent=2))
        print(json.dumps(shots, indent=2))
        return 0
    finally:
        server.terminate()


if __name__ == "__main__":
    sys.exit(main())
