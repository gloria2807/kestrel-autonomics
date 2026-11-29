import { useEffect, useMemo, useState } from "react";
import { api, post, usePoll } from "../api";
import { ActivityLog, Badge, StagePipeline, Stat, TracePlayer, TrainingChart, fmtPct } from "../components/common";
import type { Experiment, KEvent, Run } from "../types";

const DEFAULTS: Record<string, any> = {
  autopilot: { max_experiments: 60, training_timesteps: 400000, max_training_wall_s: 900, max_training_attempts: 2, n_envs: 8, max_run_wall_s: 3600, min_improvement: 0.25, max_regression_rate: 0.1 },
  break: { max_experiments: 60, max_run_wall_s: 1800 },
};

const FIELDS: [string, string, number, number, number][] = [
  ["max_experiments", "Experiment budget", 4, 400, 1],
  ["training_timesteps", "PPO steps / attempt", 2000, 2000000, 10000],
  ["max_training_attempts", "Training attempts", 1, 3, 1],
  ["max_training_wall_s", "Training wall limit (s)", 10, 3600, 10],
  ["n_envs", "Parallel sim envs", 1, 12, 1],
  ["max_run_wall_s", "Run wall limit (s)", 60, 10800, 60],
  ["min_improvement", "Gate: min improvement", 0, 1, 0.05],
  ["max_regression_rate", "Gate: max regression", 0, 1, 0.05],
];

const PROFILE_LABEL: Record<string, string> = { demo: "Demo · ~3 min", quick: "Quick · ~5 min", default: "Full · ~8 min", custom: "Custom" };

function ConfigPanel({ mode, onStarted, disabled }: { mode: string; onStarted: (id: string) => void; disabled: string | null }) {
  const [cfg, setCfg] = useState<any>(DEFAULTS[mode]);
  const [profile, setProfile] = useState<string>(mode === "autopilot" ? "demo" : "custom");
  const [chaos, setChaos] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setCfg(DEFAULTS[mode]), [mode]);
  const fields = FIELDS.filter(([k]) => k in cfg);
  return (
    <div className="card">
      <div className="card-title">{mode === "autopilot" ? "Autopilot: budget & safety limits" : "Break It: stress-test budget"}</div>
      <p className="muted small">
        {mode === "autopilot"
          ? "You don't need this button: the Sentinel starts runs on its own. Use it to start one now. Kestrel tests the baseline, hunts for failures, trains a PPO candidate on them, verifies it against the baseline on identical scenarios and writes a readiness report."
          : "Kestrel autonomously searches for disturbances that break the baseline policy and maps its failure boundaries. No training."}
      </p>
      {mode === "autopilot" && (
        <div className="seg" role="tablist">
          {["demo", "quick", "default", "custom"].map((p) => (
            <button key={p} className={`seg-btn ${profile === p ? "on" : ""}`} onClick={() => setProfile(p)}>{PROFILE_LABEL[p]}</button>
          ))}
        </div>
      )}
      {profile === "custom" && (
      <div className="form-grid">
        {fields.map(([k, label, min, max, step]) => (
          <label key={k}>
            <span>{label}</span>
            <input type="number" min={min} max={max} step={step} value={cfg[k]} onChange={(e) => setCfg({ ...cfg, [k]: +e.target.value })} />
          </label>
        ))}
      </div>
      )}
      <label className="toggle" style={{ margin: "10px 0" }} title="Injects simulator faults into ~15% of experiments to show bounded retries healing them">
        <input type="checkbox" checked={chaos} onChange={(e) => setChaos(e.target.checked)} /> Chaos mode (inject faults to show self-healing)
      </label>
      {err && <div className="error-box">{err}</div>}
      <button
        className="btn primary wide"
        disabled={!!disabled}
        title={disabled || ""}
        onClick={async () => {
          setErr(null);
          try {
            const body = profile === "custom" ? { ...cfg, mode } : { profile, mode };
            const r = await post<{ run_id: string }>("/api/runs", { ...body, chaos_rate: chaos ? 0.15 : 0, trigger: "manual" });
            onStarted(r.run_id);
          } catch (e: any) {
            setErr(e.message);
          }
        }}
      >
        {mode === "autopilot" ? "▶ Start Autopilot" : "▶ Break It"}
      </button>
      {disabled && <div className="muted small" style={{ marginTop: 6 }}>{disabled}</div>}
    </div>
  );
}

export default function RunWorkspace({
  mode,
  runId,
  setRunId,
  events,
  system,
}: {
  mode: "autopilot" | "break";
  runId: string | null;
  setRunId: (id: string | null) => void;
  events: KEvent[];
  system: any;
}) {
  const [run] = usePoll<Run>(runId ? `/api/runs/${runId}` : null, 1500);
  const [exps, setExps] = useState<Experiment[]>([]);
  const [picked, setPicked] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const runEvents = useMemo(() => events.filter((e) => e.run_id === runId), [events, runId]);

  useEffect(() => {
    if (!runId) return setExps([]);
    let alive = true;
    const go = () => api<Experiment[]>(`/api/runs/${runId}/experiments`).then((d) => alive && setExps(d)).catch(() => {});
    go();
    const h = setInterval(go, 2000);
    return () => {
      alive = false;
      clearInterval(h);
    };
  }, [runId]);

  // Live feed: follow the latest experiment that has a recorded trace.
  const latestTrace = useMemo(() => {
    for (let i = runEvents.length - 1; i >= 0; i--) if (runEvents[i].data?.trace) return runEvents[i];
    const withTrace = exps.filter((e) => e.trace_path);
    return withTrace.length ? ({ data: { trace: withTrace[withTrace.length - 1].trace_path }, message: "" } as any) : null;
  }, [runEvents, exps]);
  const [livePath, setLivePath] = useState<string | null>(null);
  useEffect(() => {
    // Hold each live trace on screen long enough to watch it (experiments run ~60x faster than real time).
    if (!follow || !latestTrace) return;
    const t = setTimeout(() => setLivePath(latestTrace.data.trace), livePath ? 0 : 0);
    return () => clearTimeout(t);
  }, [latestTrace?.data?.trace, follow]);
  const [heldPath, setHeldPath] = useState<string | null>(null);
  useEffect(() => {
    if (!follow) return;
    if (!heldPath) return setHeldPath(livePath);
    const h = setTimeout(() => setHeldPath(livePath), 9000);
    return () => clearTimeout(h);
  }, [livePath, follow, heldPath]);
  const path = follow ? heldPath || livePath : picked;
  const shownExp = exps.find((e) => e.trace_path === path);

  const search = exps.filter((e) => e.kind === "search");
  const failures = search.filter((e) => e.status === "failed");
  const pushes = search.flatMap((e) => e.metrics?.recoveries || []);
  const recovered = pushes.filter((r) => r.recovered).length;
  const active = system?.active_run === runId && run?.status === "running";
  const budget = run?.live_budget || run?.summary?.budget;
  const train = run?.training?.[run.training.length - 1];
  const ver = run?.verification?.[run.verification.length - 1];
  const progress = train?.progress || [];
  const lastP = progress[progress.length - 1];
  const lastEvent = runEvents[runEvents.length - 1];
  const disabled = system?.kill_switch?.engaged ? "Kill switch engaged — reset it before starting new work" : system?.active_run ? `Run ${system.active_run} is active` : null;
  const showConfig = !runId || (run && run.status !== "running" && run.mode !== mode) || (!active && !run);

  return (
    <div className="workspace">
      <div className="main-col">
        <TracePlayer
          path={path}
          title={
            shownExp ? (
              <>
                <span className={`dot ${shownExp.status}`} /> #{shownExp.idx} · {shownExp.kind.replace("_", " ")} · {shownExp.description}
              </>
            ) : (
              "Simulation viewport"
            )
          }
        />
        <div className="exp-strip-head">
          <span>Experiments {runId ? `· ${runId}` : ""}</span>
          <label className="toggle">
            <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> Follow live
          </label>
        </div>
        <div className="exp-grid">
          {exps.map((e) => (
            <button
              key={e.id}
              className={`exp-cell ${e.status} ${e.trace_path === path ? "sel" : ""} ${e.trace_path ? "" : "notrace"}`}
              title={`#${e.idx} ${e.kind} · ${e.policy_version}\n${e.description}\n${e.status}${e.failure_reason ? " — " + e.failure_reason : ""}${e.decision?.rationale ? "\n\n" + e.decision.rationale : ""}`}
              onClick={() => {
                if (!e.trace_path) return;
                setFollow(false);
                setPicked(e.trace_path);
              }}
            >
              <span className="exp-kind">{e.kind === "search" ? (e.line || "").replace("push_", "↗").slice(0, 9) : e.kind.replace("verify_", "v:").slice(0, 9)}</span>
            </button>
          ))}
          {!exps.length && <div className="muted pad">Experiments appear here as Kestrel runs them. Click one to replay its recorded physics.</div>}
        </div>
        {run?.boundaries && (
          <div className="card">
            <div className="card-title">Failure boundaries discovered (baseline)</div>
            <table className="tbl">
              <thead>
                <tr><th>Disturbance line</th><th>Survives up to</th><th>Fails from</th><th>Probes</th></tr>
              </thead>
              <tbody>
                {Object.entries(run.boundaries).map(([k, b]: any) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{b.max_pass_physical || "—"}</td>
                    <td className={b.min_fail_physical ? "red" : "green"}>{b.min_fail_physical || (b.robust_within_limits ? "robust within limits" : "unresolved")}</td>
                    <td>{b.experiments}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div className="side-col">
        {showConfig || !run ? (
          <ConfigPanel mode={mode} disabled={disabled} onStarted={(id) => { setRunId(id); setFollow(true); setHeldPath(null); }} />
        ) : null}
        {run && (
          <div className="card">
            <div className="card-title row">
              <span>{run.mode === "break" ? "Break It run" : "Autopilot run"}</span>
              <span className={`status-pill ${run.status}`}>{run.status}</span>
            </div>
            <StagePipeline stage={run.stage} status={run.status} mode={run.mode} />
            {active && lastEvent && <div className="now"><span className="pulse" /> {lastEvent.message}</div>}
            {run.error && run.status !== "completed" && <div className="error-box">{run.error}</div>}
            <div className="stats">
              <Stat label="Experiments" value={`${search.length}/${run.config?.max_experiments}`} sub={budget ? `${Math.max(0, budget.max_experiments - budget.experiments_used)} left` : ""} />
              <Stat label="Failures found" value={failures.length} tone={failures.length ? "red" : ""} sub={`${new Set(failures.map((f) => f.failure_reason)).size} kinds`} />
              <Stat label="Push recovery" value={pushes.length ? fmtPct(recovered / pushes.length) : "—"} sub={`${recovered}/${pushes.length} baseline`} />
              {run.mode === "autopilot" && (
                <>
                  <Stat label="PPO steps" value={lastP ? `${Math.round(lastP.timesteps / 1000)}k` : "—"} sub={train ? `${train.policy_version} · ${train.status}` : "not started"} />
                  <Stat label="Verification" value={ver ? (ver.passed ? "PASSED" : "REJECTED") : "—"} tone={ver ? (ver.passed ? "green" : "red") : ""} sub={ver ? `${fmtPct(ver.failure_suite.baseline_pass_rate)} → ${fmtPct(ver.failure_suite.candidate_pass_rate)}` : "pending"} />
                  <Stat label="Wall clock" value={budget ? `${Math.round(budget.wall_s)}s` : "—"} sub={budget ? `limit ${budget.max_run_wall_s}s` : ""} />
                </>
              )}
            </div>
            {budget?.cost && (
              <div className="cost-meter" title="Cost so far. Default mode spends no money: CPU and simulation only">
                <span className="cost-k">Cost so far</span>
                <span><b>{budget.cost.cpu_s}</b> CPU-s</span>
                <span><b>{budget.cost.sim_seconds}</b> sim-s</span>
                <span><b>{budget.cost.episodes}</b> episodes</span>
                <span><b>{Math.round(budget.cost.ppo_steps / 1000)}k</b> PPO steps</span>
                <span><b>${budget.cost.usd_total.toFixed(2)}</b> API</span>
              </div>
            )}
            {run.config?.trigger && <div className="muted small" style={{ marginBottom: 8 }}>Trigger: <b>{run.config.trigger}</b>{run.config.incident_id ? ` · incident ${run.config.incident_id}` : ""}{run.config.profile ? ` · profile ${run.config.profile}` : ""}{run.config.chaos_rate ? ` · chaos ${run.config.chaos_rate}` : ""}</div>}
            {!active && run.status !== "running" && (
              <div className="row gap">
                <button className="btn" onClick={() => setRunId(null)}>New run</button>
                {["interrupted", "killed", "failed"].includes(run.status) && (
                  <button className="btn" disabled={!!disabled} onClick={() => post(`/api/runs/${run.id}/resume`, {}).catch((e) => alert(e.message))}>Resume</button>
                )}
              </div>
            )}
          </div>
        )}
        {run?.mode === "autopilot" && (
          <div className="card">
            <div className="card-title">Training progress (actual SB3 rollouts)</div>
            <TrainingChart progress={progress} />
            {ver && (
              <div className="checks">
                {ver.checks.map((c: any) => (
                  <div key={c.name} className="check"><Badge ok={c.passed} /> <b>{c.name}</b><div className="muted small">{c.detail}</div></div>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="card grow">
          <div className="card-title">Live activity (backend audit events)</div>
          <ActivityLog events={runId ? runEvents : events.slice(-200)} onPick={(e) => { setFollow(false); setPicked(e.data.trace); }} height={340} />
        </div>
      </div>
    </div>
  );
}
