import { useEffect, useMemo, useState } from "react";
import { api, post, usePoll } from "../api";
import { Badge, TiltChart, fmtPct, useTrace } from "../components/common";
import RobotView from "../three/RobotView";
import { frameAt, traceDuration, traceSource, useClock } from "../three/player";
import type { Run } from "../types";

export function DualPlayer({ a, b, la, lb }: { a: string | null; b: string | null; la: string; lb: string }) {
  const ta = useTrace(a).trace;
  const tb = useTrace(b).trace;
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const dur = Math.max(traceDuration(ta), traceDuration(tb));
  const { t, tRef, seek } = useClock(dur, playing, speed);
  useEffect(() => seek(0), [a, b]);
  const sa = useMemo(() => traceSource(ta, tRef), [ta]);
  const sb = useMemo(() => traceSource(tb, tRef), [tb]);
  const verdict = (tr: any) =>
    tr && t >= traceDuration(tr) - 0.05 ? (
      <div className={`vp-verdict ${tr.metrics.passed ? "pass" : "fail"}`}>
        {tr.metrics.passed ? "PASSED" : `FAILED · ${tr.metrics.failure_reason}`}
        <span>{tr.metrics.distance_m.toFixed(2)} m · peak tilt {Math.min(tr.metrics.max_tilt_deg, 180).toFixed(0)}°</span>
      </div>
    ) : null;
  const hud = (tr: any) => {
    if (!tr) return null;
    const tel = tr.telemetry[frameAt(tr.frames, t)];
    return tel ? (
      <div className="vp-hud">
        <div>t <b>{tel.t.toFixed(2)}s</b></div>
        <div>tilt <b className={tel.tilt > 40 ? "red" : ""}>{tel.tilt.toFixed(1)}°</b></div>
        <div>x <b>{tel.x.toFixed(2)} m</b></div>
        <div>residual <b>{tel.residual.toFixed(2)}</b></div>
        {Math.hypot(tel.push[0], tel.push[1]) > 1 && <div className="red">PUSH {Math.hypot(tel.push[0], tel.push[1]).toFixed(0)} N</div>}
      </div>
    ) : null;
  };
  return (
    <div className="player">
      <div className="dual">
        <RobotView scene={ta?.scene || null} source={sa} accent="#a15c07" label={<><div className="vp-title">{la}</div><div className="vp-sub">baseline · <code>{ta?.policy_version}</code></div></>} overlay={<>{hud(ta)}{verdict(ta)}</>} />
        <RobotView scene={tb?.scene || null} source={sb} accent="#0e8a55" label={<><div className="vp-title">{lb}</div><div className="vp-sub">candidate · <code>{tb?.policy_version}</code></div></>} overlay={<>{hud(tb)}{verdict(tb)}</>} />
      </div>
      <div className="transport">
        <button className="btn sm" onClick={() => setPlaying(!playing)}>{playing ? "❚❚" : "▶"}</button>
        <button className="btn sm" onClick={() => seek(0)}>⟲</button>
        <input type="range" min={0} max={dur || 1} step={0.02} value={t} onChange={(e) => seek(+e.target.value)} />
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)}>
          {[0.25, 0.5, 1, 2].map((s) => <option key={s} value={s}>{s}×</option>)}
        </select>
      </div>
      <div className="legend"><span className="sw amber" /> baseline tilt <span className="sw cyan" /> candidate tilt <span className="sw red" /> 60° fall threshold</div>
      <TiltChart trace={ta} compare={tb} t={t} height={120} />
    </div>
  );
}

export default function Recovery({ runId, setRunId }: { runId: string | null; setRunId: (id: string) => void }) {
  const [runs] = usePoll<Run[]>("/api/runs", 5000);
  const withVer = (runs || []).filter((r) => r.mode === "autopilot");
  const rid = runId && withVer.find((r) => r.id === runId) ? runId : withVer[0]?.id || null;
  const [run] = usePoll<Run>(rid ? `/api/runs/${rid}` : null, 4000);
  const vers = run?.verification || [];
  // -1 = the final attempt (the one the decision was made on); buttons select earlier attempts.
  const [attempt, setAttempt] = useState(-1);
  const ver = attempt < 0 ? vers[vers.length - 1] : vers[Math.min(attempt, vers.length - 1)];
  const targets = (ver?.comparisons || []).filter((c: any) => c.suite === "target" || (c.suite === "nominal" && c.baseline._trace));
  const [sel, setSel] = useState(0);
  const cur = targets[Math.min(sel, targets.length - 1)];
  const [custom, setCustom] = useState<any>(null);
  const [cform, setCform] = useState({ magnitude_n: 190, direction_deg: 90, start_s: 2.0, friction: 1.0, obstacle_height_m: 0 });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [pols] = usePoll<any>("/api/policies", 8000);

  return (
    <div className="workspace">
      <div className="main-col">
        {custom ? (
          <DualPlayer a={custom.results[0].trace} b={custom.results[1]?.trace} la={custom.description} lb={custom.description} />
        ) : cur ? (
          <DualPlayer a={cur.baseline._trace} b={cur.candidate._trace} la={cur.description} lb={cur.description} />
        ) : (
          <div className="card pad">
            <div className="card-title">No verification yet</div>
            <p className="muted">Run Autopilot first. Once a candidate has been trained, Kestrel replays the baseline and the candidate on the identical failure scenarios and you can compare their recorded physics here, side by side.</p>
          </div>
        )}
      </div>
      <div className="side-col">
        <div className="card">
          <div className="card-title">Run</div>
          <select className="wide" value={rid || ""} onChange={(e) => { setRunId(e.target.value); setCustom(null); setSel(0); }}>
            {withVer.map((r) => <option key={r.id} value={r.id}>{r.id} · {r.status}</option>)}
          </select>
          {vers.length > 1 && (
            <div className="row gap" style={{ marginTop: 8 }}>
              {vers.map((v: any, i: number) => (
                <button key={i} className={`btn sm ${(attempt < 0 ? i === vers.length - 1 : i === attempt) ? "primary" : ""}`} onClick={() => { setAttempt(i); setCustom(null); }}>attempt {v.attempt}: {v.passed ? "passed" : "rejected"}</button>
              ))}
            </div>
          )}
          {ver && (
            <>
              <div className="verdict-line">
                <Badge ok={ver.passed}>{ver.passed ? "VERIFIED" : "REJECTED"}</Badge> <code>{ver.candidate}</code> vs <code>{ver.baseline}</code>
              </div>
              <table className="tbl">
                <thead><tr><th>Suite</th><th>n</th><th>Baseline</th><th>Candidate</th><th>Fixed/Broken</th></tr></thead>
                <tbody>
                  {Object.entries(ver.suites).map(([k, s]: any) => (
                    <tr key={k}><td>{k}</td><td>{s.n}</td><td>{fmtPct(s.baseline_pass_rate)}</td><td className={s.candidate_pass_rate > s.baseline_pass_rate ? "green" : s.candidate_pass_rate < s.baseline_pass_rate ? "red" : ""}>{fmtPct(s.candidate_pass_rate)}</td><td>{s.fixed}/{s.broken}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
        {targets.length > 0 && (
          <div className="card">
            <div className="card-title">Identical scenarios (recorded)</div>
            <div className="cmp-list">
              {targets.map((c: any, i: number) => (
                <button key={c.case_id} className={`cmp-row ${i === sel && !custom ? "sel" : ""}`} onClick={() => { setSel(i); setCustom(null); }}>
                  <span className="cmp-desc">{c.description}</span>
                  <span className="cmp-res"><Badge ok={c.baseline.passed} /> → <Badge ok={c.candidate.passed} /></span>
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="card">
          <div className="card-title">Custom comparison</div>
          <p className="muted small">Runs both policies now, on one identical validated scenario, and replays their recorded physics.</p>
          <div className="form-grid">
            {Object.entries(cform).map(([k, v]) => (
              <label key={k}><span>{k}</span><input type="number" step="any" value={v} onChange={(e) => setCform({ ...cform, [k]: +e.target.value })} /></label>
            ))}
          </div>
          {err && <div className="error-box">{err}</div>}
          <button
            className="btn primary wide"
            disabled={busy || !ver}
            onClick={async () => {
              setBusy(true); setErr(null);
              try {
                const sc: any = { friction: cform.friction, obstacle_height_m: cform.obstacle_height_m };
                if (cform.magnitude_n > 0) sc.pushes = [{ magnitude_n: cform.magnitude_n, direction_deg: cform.direction_deg, start_s: cform.start_s, duration_s: 0.15 }];
                const r = await post("/api/compare", { scenario: sc, policies: [ver.baseline, ver.candidate] });
                setCustom(r);
              } catch (e: any) { setErr(e.message); }
              setBusy(false);
            }}
          >{busy ? "Simulating…" : "Run baseline vs candidate"}</button>
          {custom && (
            <div className="small" style={{ marginTop: 8 }}>
              {custom.results.map((r: any) => <div key={r.policy}><Badge ok={r.metrics.passed} /> <code>{r.policy}</code> {r.metrics.failure_reason || ""} · {r.metrics.distance_m} m</div>)}
            </div>
          )}
          {pols && <div className="muted small" style={{ marginTop: 8 }}>Active policy: <code>{pols.active}</code></div>}
        </div>
      </div>
    </div>
  );
}
