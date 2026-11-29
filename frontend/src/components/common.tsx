import { useEffect, useMemo, useRef, useState } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { loadTrace } from "../api";
import RobotView from "../three/RobotView";
import { frameAt, traceDuration, traceSource, useClock } from "../three/player";
import type { KEvent, Trace } from "../types";

export function Stat({ label, value, sub, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string }) {
  return (
    <div className={`stat ${tone || ""}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function Badge({ ok, children }: { ok: boolean | null | undefined; children?: React.ReactNode }) {
  const cls = ok == null ? "badge neutral" : ok ? "badge pass" : "badge fail";
  return <span className={cls}>{children ?? (ok == null ? "—" : ok ? "PASS" : "FAIL")}</span>;
}

export const STAGES = ["baseline", "search", "analysis", "training", "verification", "report"];
const STAGE_LABEL: Record<string, string> = {
  baseline: "Baseline",
  search: "Stress search",
  analysis: "Failure analysis",
  training: "PPO training",
  verification: "Verification",
  report: "Report",
};

export function StagePipeline({ stage, status, mode }: { stage?: string; status?: string; mode?: string }) {
  const stages = mode === "break" ? ["baseline", "search", "report"] : STAGES;
  const cur = stages.indexOf(stage || "");
  const done = status && status !== "running" && status !== "pending";
  return (
    <div className="pipeline">
      {stages.map((s, i) => {
        const state = done ? (i <= cur ? "done" : "skip") : i < cur ? "done" : i === cur ? "active" : "todo";
        return (
          <div key={s} className={`pipe-step ${state}`}>
            <div className="pipe-dot" />
            <div className="pipe-name">{STAGE_LABEL[s]}</div>
          </div>
        );
      })}
    </div>
  );
}

const LEVEL_CLS: Record<string, string> = { warning: "warn", error: "err", info: "" };

export function ActivityLog({ events, onPick, height = 300 }: { events: KEvent[]; onPick?: (e: KEvent) => void; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [stick, setStick] = useState(true);
  useEffect(() => {
    if (stick && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [events, stick]);
  return (
    <div
      className="log"
      style={{ height }}
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget;
        setStick(el.scrollHeight - el.scrollTop - el.clientHeight < 30);
      }}
    >
      {events.map((e) => (
        <div
          key={e.id}
          className={`log-row ${LEVEL_CLS[e.level] || ""} ${e.data?.trace && onPick ? "clickable" : ""} t-${e.type}`}
          onClick={() => e.data?.trace && onPick?.(e)}
          title={e.data?.trace ? "Click to replay this experiment" : undefined}
        >
          <span className="log-ts">{new Date(e.ts * 1000).toLocaleTimeString([], { hour12: false })}</span>
          <span className="log-type">{e.type.replace(/_/g, " ")}</span>
          <span className="log-msg">{e.message}</span>
        </div>
      ))}
      {!events.length && <div className="muted pad">No activity yet.</div>}
    </div>
  );
}

export function useTrace(path: string | null | undefined) {
  const [trace, setTrace] = useState<Trace | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!path) {
      setTrace(null);
      return;
    }
    let alive = true;
    loadTrace(path)
      .then((t) => alive && (setTrace(t), setErr(null)))
      .catch((e) => alive && setErr(String(e)));
    return () => {
      alive = false;
    };
  }, [path]);
  return { trace, err };
}

export function TiltChart({ trace, t, compare, height = 110 }: { trace: Trace | null; t: number; compare?: Trace | null; height?: number }) {
  const data = useMemo(() => {
    if (!trace) return [];
    const n = Math.max(trace.telemetry.length, compare?.telemetry.length || 0);
    const out = [];
    for (let i = 0; i < n; i++) {
      const a = trace.telemetry[i];
      const b = compare?.telemetry[i];
      out.push({ t: (a || b)!.t, tilt: a ? Math.min(a.tilt, 90) : null, tilt2: b ? Math.min(b.tilt, 90) : null, push: a ? Math.hypot(a.push[0], a.push[1]) : null });
    }
    return out;
  }, [trace, compare]);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -18 }}>
        <CartesianGrid stroke="#dfeae3" vertical={false} />
        <XAxis dataKey="t" type="number" domain={[0, "dataMax"]} tick={{ fontSize: 10, fill: "#6b7d72" }} tickFormatter={(v) => `${v}s`} />
        <YAxis domain={[0, 90]} tick={{ fontSize: 10, fill: "#6b7d72" }} ticks={[0, 30, 60, 90]} />
        <ReferenceLine y={60} stroke="#b42318" strokeDasharray="3 3" />
        <ReferenceLine x={t} stroke="#163126" strokeOpacity={0.35} />
        <Line dataKey="tilt" stroke="#a15c07" dot={false} strokeWidth={1.6} isAnimationActive={false} name="tilt° baseline" />
        {compare && <Line dataKey="tilt2" stroke="#0e8a55" dot={false} strokeWidth={1.6} isAnimationActive={false} name="tilt° candidate" />}
        <Tooltip contentStyle={{ background: "#fff", border: "1px solid #dfeae3", borderRadius: 8, color: "#163126", fontSize: 11 }} labelFormatter={(v) => `t=${v}s`} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** A 3D viewport replaying one recorded trace with transport controls and telemetry. */
export function TracePlayer({ path, title, autoplay = true, accent }: { path: string | null | undefined; title?: React.ReactNode; autoplay?: boolean; accent?: string }) {
  const { trace, err } = useTrace(path);
  const [playing, setPlaying] = useState(autoplay);
  const [speed, setSpeed] = useState(1);
  const dur = traceDuration(trace);
  const { t, tRef, seek } = useClock(dur, playing, speed);
  useEffect(() => seek(0), [path]);
  const src = useMemo(() => traceSource(trace, tRef), [trace]);
  const tel = trace ? trace.telemetry[frameAt(trace.frames, t)] : null;
  const m = trace?.metrics;
  return (
    <div className="player">
      <RobotView
        scene={trace?.scene || null}
        source={src}
        accent={accent}
        label={
          <>
            <div className="vp-title">{title}</div>
            {trace && (
              <div className="vp-sub">
                Recorded MuJoCo states · policy <code>{trace.policy_version}</code>
              </div>
            )}
          </>
        }
        overlay={
          <>
            {tel && (
              <div className="vp-hud">
                <div>t <b>{tel.t.toFixed(2)}s</b></div>
                <div>tilt <b className={tel.tilt > 40 ? "red" : ""}>{tel.tilt.toFixed(1)}°</b></div>
                <div>x <b>{tel.x.toFixed(2)} m</b></div>
                <div>height <b>{tel.height.toFixed(2)} m</b></div>
                <div>feet <b>{tel.feet.map((f) => (f ? "●" : "○")).join("")}</b></div>
                {Math.hypot(tel.push[0], tel.push[1]) > 1 && <div className="red">PUSH {Math.hypot(tel.push[0], tel.push[1]).toFixed(0)} N</div>}
              </div>
            )}
            {m && t >= dur - 0.05 && (
              <div className={`vp-verdict ${m.passed ? "pass" : "fail"}`}>
                {m.passed ? "PASSED" : `FAILED · ${m.failure_reason}`}
                <span>{m.distance_m.toFixed(2)} m · peak tilt {Math.min(m.max_tilt_deg, 180).toFixed(0)}°</span>
              </div>
            )}
            {!trace && <div className="vp-empty">{err ? `Trace error: ${err}` : path ? "Loading trace…" : "No experiment selected"}</div>}
          </>
        }
      />
      <div className="transport">
        <button className="btn sm" onClick={() => setPlaying(!playing)}>{playing ? "❚❚" : "▶"}</button>
        <button className="btn sm" onClick={() => seek(0)}>⟲</button>
        <input type="range" min={0} max={dur || 1} step={0.02} value={t} onChange={(e) => seek(+e.target.value)} />
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)}>
          {[0.25, 0.5, 1, 2].map((s) => (
            <option key={s} value={s}>{s}×</option>
          ))}
        </select>
      </div>
      <TiltChart trace={trace} t={t} height={90} />
    </div>
  );
}

export function TrainingChart({ progress }: { progress: any[] }) {
  if (!progress?.length) return <div className="muted pad">Waiting for first PPO rollout…</div>;
  return (
    <ResponsiveContainer width="100%" height={140}>
      <AreaChart data={progress} margin={{ top: 6, right: 8, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#dfeae3" vertical={false} />
        <XAxis dataKey="timesteps" tick={{ fontSize: 10, fill: "#6b7d72" }} tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
        <YAxis yAxisId="f" domain={[0, 1]} tick={{ fontSize: 10, fill: "#6b7d72" }} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
        <YAxis yAxisId="r" orientation="right" tick={{ fontSize: 10, fill: "#6b7d72" }} />
        <Area yAxisId="f" dataKey="fall_rate" stroke="#b42318" fill="#b4231814" isAnimationActive={false} name="rollout fall rate" />
        <Line yAxisId="r" dataKey="mean_return" stroke="#0e8a55" dot={false} isAnimationActive={false} name="mean return" />
        <Area yAxisId="r" dataKey="mean_return" stroke="#0e8a55" fill="#0e8a5514" isAnimationActive={false} name="mean return" />
        <Tooltip contentStyle={{ background: "#fff", border: "1px solid #dfeae3", borderRadius: 8, color: "#163126", fontSize: 11 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export const fmtPct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
