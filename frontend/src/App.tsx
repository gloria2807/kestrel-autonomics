import { useCallback, useEffect, useState } from "react";
import { post, useEventStream, usePoll } from "./api";
import Playground from "./modes/Playground";
import Recovery from "./modes/Recovery";
import Report from "./modes/Report";
import RunWorkspace from "./modes/RunWorkspace";
import Sentinel from "./modes/Sentinel";
import Trace from "./modes/Trace";
import type { KEvent, Run } from "./types";

const MODES = [
  ["sentinel", "Sentinel"],
  ["autopilot", "Autopilot"],
  ["break", "Break It"],
  ["recovery", "Recovery"],
  ["trace", "Trace"],
  ["report", "Report"],
  ["playground", "Playground"],
] as const;
type Mode = (typeof MODES)[number][0];

function KillSwitch({ system, refresh }: { system: any; refresh: () => void }) {
  const ks = system?.kill_switch;
  const [busy, setBusy] = useState(false);
  if (ks?.engaged)
    return (
      <div className="kill engaged">
        <span>Stopped by {ks.triggered_by} · {new Date(ks.at * 1000).toLocaleTimeString()}</span>
        <button
          className="btn sm"
          disabled={busy || !!system?.active_run}
          title={system?.active_run ? "waiting for the active run to shut down" : "Allow new jobs to start"}
          onClick={async () => {
            setBusy(true);
            await post("/api/kill/reset", { triggered_by: "operator (web UI)" }).catch((e) => alert(e.message));
            setBusy(false);
            refresh();
          }}
        >
          Reset
        </button>
      </div>
    );
  return (
    <button
      className="kill"
      disabled={busy}
      onClick={async () => {
        if (!confirm("Emergency stop: halt the orchestrator, cancel pending experiments, terminate training and block new jobs until reset?")) return;
        setBusy(true);
        await post("/api/kill", { triggered_by: "operator (web UI)", reason: "emergency stop button" }).catch((e) => alert(e.message));
        setBusy(false);
        refresh();
      }}
    >
      Emergency stop
    </button>
  );
}

export default function App() {
  const [mode, setMode] = useState<Mode>(() => {
    try {
      const m = localStorage.getItem("kestrel.mode") as Mode | null;
      if (m && MODES.some(([k]) => k === m)) return m;
    } catch {}
    return "sentinel";
  });
  const [runId, setRunId] = useState<string | null>(null);
  const [events, setEvents] = useState<KEvent[]>([]);
  const [system, , refreshSystem] = usePoll<any>("/api/system", 2000);
  const [runs] = usePoll<Run[]>("/api/runs", 4000);

  useEffect(() => {
    try { localStorage.setItem("kestrel.mode", mode); } catch {}
  }, [mode]);

  // Follow the agent: when the Sentinel (or anyone) starts a new run, show it live.
  const [lastActive, setLastActive] = useState<string | null>(null);
  useEffect(() => {
    const a = system?.active_run || null;
    if (a && a !== lastActive) {
      setLastActive(a);
      if (lastActive !== null || mode === "sentinel") {
        setRunId(a);
        if (mode === "sentinel" || mode === "report" || mode === "trace") setMode("autopilot");
      }
    } else if (!a && lastActive) setLastActive(null);
  }, [system?.active_run]);

  // Attach to the active (or most recent) run automatically — survives page refresh.
  useEffect(() => {
    if (system?.active_run && system.active_run !== runId) setRunId(system.active_run);
    else if (!runId && runs?.length) {
      const m = mode === "break" ? "break" : "autopilot";
      const r = runs.find((x) => x.mode === m);
      if (r) setRunId(r.id);
    }
  }, [system?.active_run, runs, mode]);

  const onEvent = useCallback((e: KEvent) => setEvents((prev) => (prev.length > 2500 ? [...prev.slice(-2000), e] : [...prev, e])), []);
  const connected = useEventStream(onEvent);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">
            <svg width="16" height="16" viewBox="0 0 24 24"><path d="M2 14 L12 4 L22 14 L16 12 L12 20 L8 12 Z" fill="#fff" /><circle cx="18.5" cy="18.5" r="2.5" fill="#2bd98a" /></svg>
          </span>
          <span>kestrel</span>
          <span className="brand-sub">Robot reliability lab</span>
        </div>
        <nav className="tabs">
          {MODES.map(([k, l]) => (
            <button key={k} className={`tab ${mode === k ? "active" : ""}`} onClick={() => { setMode(k); if (k === "autopilot" || k === "break") setRunId(null); }}>{l}</button>
          ))}
        </nav>
        <div className="sysbar">
          <span className={`conn ${connected ? "on" : ""}`} title="Live event stream">{connected ? "● Live" : "○ Offline"}</span>
          {system && (
            <>
              <span>CPU {Math.round(system.cpu_percent)}%</span>
              <span>RAM {system.ram_used_gb}/{system.ram_total_gb} GB</span>
              <span title="training subprocess">{system.training_process ? `PPO pid ${system.training_process.pid} · ${system.training_process.workers} workers · ${system.training_process.rss_mb} MB` : "no training proc"}</span>
              {system.active_run && <span className="active-run">● {system.stage}</span>}
              {system.sentinel && <span className={`sentinel-pill ${system.sentinel.state?.startsWith("paused") ? "off" : ""}`} title={system.sentinel.last_action}>Sentinel: {system.sentinel.state}</span>}
            </>
          )}
          <KillSwitch system={system} refresh={refreshSystem} />
        </div>
      </header>
      <main className="content">
        {(mode === "autopilot" || mode === "break") && <RunWorkspace mode={mode} runId={runId} setRunId={setRunId} events={events} system={system} />}
        {mode === "recovery" && <Recovery runId={runId} setRunId={setRunId} />}
        {mode === "playground" && <Playground />}
        {mode === "report" && <Report runId={runId} setRunId={setRunId} />}
        {mode === "sentinel" && <Sentinel system={system} openRun={(id) => { setRunId(id); setMode("autopilot"); }} />}
        {mode === "trace" && <Trace runId={runId} setRunId={setRunId} />}
      </main>
    </div>
  );
}
