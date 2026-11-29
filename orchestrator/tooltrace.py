"""The run receipt: every action the agent takes is a typed tool call recorded as
{step, stage, tool, saw, decided, args, result, status, duration, cpu}.

Records go to the `tool_calls` table, to traces/<run>/trace.jsonl (one JSON object per line,
readable without Kestrel), and to the audit event stream for live monitoring.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

from common import db
from common.safety import safe_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, step INTEGER, ts REAL, stage TEXT, tool TEXT,
  saw TEXT, decided TEXT, args_json TEXT, result_json TEXT, status TEXT, duration_s REAL, cpu_s REAL
);
CREATE INDEX IF NOT EXISTS tc_run ON tool_calls(run_id, step);
"""


def _compact(v: Any, limit: int = 4000) -> Any:
    s = json.dumps(v, default=str)
    if len(s) <= limit:
        return json.loads(s)
    return {"_truncated": True, "preview": s[:limit]}


class Cost:
    """Resources consumed by a run ("cost so far"). Kestrel's default mode spends no money:
    the cost is CPU time and simulation. LLM tokens/$ are tracked when the optional LLM is used."""

    LLM_PRICE = {"claude-opus-5-5": (4.0, 20.0)}  # $ per 1M input / output tokens

    def __init__(self):
        self.lock = threading.Lock()
        self.cpu_s_backend = 0.0
        self.cpu_s_training = 0.0
        self.sim_seconds = 0.0
        self.episodes = 0
        self.ppo_steps = 0
        self.llm_input_tokens = 0
        self.llm_output_tokens = 0
        self.llm_usd = 0.0

    def start_backend_clock(self) -> None:
        """Call from the orchestrator thread: CPU time of that thread is the run's backend cost."""
        self._thread_id = threading.get_ident()
        self._cpu0 = time.thread_time() - self.cpu_s_backend

    def refresh_backend_cpu(self) -> None:
        if getattr(self, "_thread_id", None) == threading.get_ident():
            self.cpu_s_backend = time.thread_time() - self._cpu0

    def add_llm(self, model: str, inp: int, out: int) -> None:
        pi, po = self.LLM_PRICE.get(model, (4.0, 20.0))
        with self.lock:
            self.llm_input_tokens += inp
            self.llm_output_tokens += out
            self.llm_usd += inp / 1e6 * pi + out / 1e6 * po

    def snapshot(self) -> dict:
        return {"cpu_s": round(self.cpu_s_backend + self.cpu_s_training, 1),
                "cpu_s_backend": round(self.cpu_s_backend, 1), "cpu_s_training": round(self.cpu_s_training, 1),
                "sim_seconds": round(self.sim_seconds, 1), "episodes": self.episodes, "ppo_steps": self.ppo_steps,
                "llm_input_tokens": self.llm_input_tokens, "llm_output_tokens": self.llm_output_tokens,
                "llm_usd": round(self.llm_usd, 4), "usd_total": round(self.llm_usd, 4)}


class ToolTrace:
    def __init__(self, run_id: str, trace_dir: Path, cost: Optional[Cost] = None):
        self.run_id = run_id
        self.path = safe_path(trace_dir / "trace.jsonl")
        self.cost = cost or Cost()
        self.lock = threading.Lock()
        db.connect().executescript(SCHEMA)
        row = db.one("SELECT MAX(step) m FROM tool_calls WHERE run_id=?", (run_id,))
        self.step = (row["m"] or 0) if row else 0

    @contextmanager
    def call(self, tool: str, args: dict, saw: str = "", decided: str = "", stage: str = ""):
        """Usage:  with trace.call("run_experiment", {...}, saw=..., decided=...) as rec: rec["result"] = {...}"""
        with self.lock:
            self.step += 1
            step = self.step
        rec: dict = {"result": None}
        t0, c0 = time.time(), time.thread_time()
        status = "ok"
        try:
            yield rec
        except BaseException as e:
            from common.safety import KillSwitchEngaged

            status = "cancelled" if isinstance(e, KillSwitchEngaged) else "error"
            rec["result"] = rec.get("result") or {"error": f"{type(e).__name__}: {e}"}
            raise
        finally:
            dur = time.time() - t0
            cpu = time.thread_time() - c0
            self.cost.refresh_backend_cpu()
            saw = rec.get("saw", saw)
            decided = rec.get("decided", decided)
            entry = {"run_id": self.run_id, "step": step, "ts": round(t0, 3), "stage": stage, "tool": tool,
                     "saw": saw, "decided": decided, "args": _compact(args), "result": _compact(rec.get("result")),
                     "status": status, "duration_s": round(dur, 3), "cpu_s": round(cpu, 3),
                     "cost_so_far": self.cost.snapshot()}
            db.execute("INSERT INTO tool_calls(run_id, step, ts, stage, tool, saw, decided, args_json, result_json, "
                       "status, duration_s, cpu_s) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (self.run_id, step, t0, stage, tool, saw, decided, json.dumps(entry["args"]),
                        json.dumps(entry["result"]), status, dur, cpu))
            with self.lock, open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, default=str) + "\n")


def tool_calls(run_id: str, after_step: int = 0, limit: int = 5000) -> list[dict]:
    db.connect().executescript(SCHEMA)
    rows = db.query("SELECT * FROM tool_calls WHERE run_id=? AND step>? ORDER BY step LIMIT ?",
                    (run_id, after_step, limit))
    for r in rows:
        r["args"] = db.loads(r.pop("args_json"))
        r["result"] = db.loads(r.pop("result_json"))
    return rows
