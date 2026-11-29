import { useMemo, useState } from "react";
import { usePoll } from "../api";
import type { Run } from "../types";

const TOOL_TONE: Record<string, string> = {
  run_experiment: "sim",
  propose_next_experiment: "think",
  analyse_failures: "think",
  train_candidate: "train",
  verify_candidate: "verify",
  promote_candidate: "ok",
  reject_candidate: "bad",
  parse_incident: "think",
  verify_baseline_integrity: "verify",
  write_report: "ok",
};

function summary(r: any): string {
  if (r == null) return "—";
  if (typeof r !== "object") return String(r);
  if ("passed" in r && "failure_reason" in r) return r.passed ? `PASS · ${r.distance_m} m` : r.passed === false ? `FAIL · ${r.failure_reason}` : `error · ${r.error}`;
  if ("scenario" in r) return `${r.operator}: ${r.scenario}`;
  if ("failure_suite" in r) return `gate ${r.passed ? "PASSED" : "FAILED"} · ${Math.round(r.failure_suite.baseline_pass_rate * 100)}% → ${Math.round(r.failure_suite.candidate_pass_rate * 100)}%`;
  if ("targets" in r) return `${r.targets} targets, ${r.regression_suite} regression`;
  if ("checkpoint" in r) return r.checkpoint ? "checkpoint saved" : "no checkpoint";
  if ("conditions" in r) return `${r.conditions.length} conditions, ${r.injections_ignored.length} instructions ignored`;
  if ("headline" in r) return r.headline;
  if ("integrity" in r) return `sha256 ${String(r.sha256).slice(0, 12)} ok`;
  if ("status" in r) return r.status;
  return JSON.stringify(r).slice(0, 90);
}

export default function Trace({ runId, setRunId }: { runId: string | null; setRunId: (id: string) => void }) {
  const [runs] = usePoll<Run[]>("/api/runs", 5000);
  const rid = runId || runs?.[0]?.id || null;
  const [calls] = usePoll<any[]>(rid ? `/api/runs/${rid}/tools` : null, 2000);
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState<number | null>(null);
  const shown = useMemo(() => (calls || []).filter((c) => filter === "all" || (filter === "decisions" ? c.tool !== "run_experiment" : c.tool === filter)), [calls, filter]);
  const last = calls?.[calls.length - 1];
  const counts = useMemo(() => {
    const m: Record<string, number> = {};
    (calls || []).forEach((c) => (m[c.tool] = (m[c.tool] || 0) + 1));
    return m;
  }, [calls]);

  return (
    <div className="report doc trace-page">
      <div className="doc-toolbar">
        <div className="doc-eyebrow">Run receipt: what it saw, what it decided, which tool it called, what came back</div>
        <div className="row gap">
          <select value={rid || ""} onChange={(e) => setRunId(e.target.value)}>
            {(runs || []).map((r) => <option key={r.id} value={r.id}>{r.id} · {r.mode} · {r.status}</option>)}
          </select>
          {rid && <a className="btn sm" href={`/api/runs/${rid}/trace.jsonl`}>Download trace.jsonl</a>}
        </div>
      </div>
      <div className="figures">
        <div className="figure"><div className="figure-label">Tool calls</div><div className="figure-row"><span className="figure-value">{calls?.length ?? "—"}</span></div><div className="figure-note">{Object.entries(counts).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")}</div></div>
        <div className="figure"><div className="figure-label">Human approvals</div><div className="figure-row"><span className="figure-value up">0</span></div><div className="figure-note">no step in this trace waited for a person</div></div>
        <div className="figure"><div className="figure-label">Agent time</div><div className="figure-row"><span className="figure-value">{calls?.length ? `${Math.round((calls[calls.length - 1].ts + calls[calls.length - 1].duration_s - calls[0].ts) / 6) / 10} min` : "—"}</span></div><div className="figure-note">first call to last result{last ? ` · last: ${last.tool}` : ""}</div></div>
        <div className="figure"><div className="figure-label">Errors / cancelled</div><div className="figure-row"><span className="figure-value">{(calls || []).filter((c) => c.status !== "ok").length}</span></div><div className="figure-note">retried or surfaced, never hidden</div></div>
      </div>
      <div className="row gap">
        {["all", "decisions", "run_experiment", "train_candidate", "verify_candidate"].map((f) => (
          <button key={f} className={`btn sm ${filter === f ? "primary" : ""}`} onClick={() => setFilter(f)}>{f.replace(/_/g, " ")}</button>
        ))}
      </div>
      <div className="trace-list">
        {shown.map((c) => (
          <div key={c.step} className={`trace-row ${TOOL_TONE[c.tool] || ""} ${c.status}`} onClick={() => setOpen(open === c.step ? null : c.step)}>
            <div className="trace-step">#{c.step}</div>
            <div className="trace-main">
              <div className="trace-head">
                <span className={`tool-pill ${TOOL_TONE[c.tool] || ""}`}>{c.tool}</span>
                <span className="muted small">{c.stage} · {c.duration_s.toFixed(2)}s{c.status !== "ok" ? ` · ${c.status}` : ""}</span>
              </div>
              <div className="trace-grid">
                <div><span>saw</span>{c.saw || "—"}</div>
                <div><span>decided</span>{c.decided || "—"}</div>
                <div><span>result</span>{summary(c.result)}</div>
              </div>
              {open === c.step && <pre className="trace-json">{JSON.stringify({ args: c.args, result: c.result }, null, 2)}</pre>}
            </div>
          </div>
        ))}
        {!shown.length && <div className="muted pad">No tool calls recorded for this run yet. Runs recorded before tool tracing existed have audit events only.</div>}
      </div>
    </div>
  );
}
