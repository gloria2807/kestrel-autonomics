import { useEffect, useMemo, useRef, useState } from "react";
import { usePoll } from "../api";
import RobotView, { type PoseSample } from "../three/RobotView";
import type { SceneDesc } from "../types";

export default function Playground() {
  const [pols] = usePoll<any>("/api/policies", 8000);
  const [policy, setPolicy] = useState("baseline-cpg-v1");
  const [sc, setSc] = useState({ friction: 1.0, terrain_roughness_m: 0.0, obstacle_height_m: 0.0, payload_kg: 0.0, motor_strength: 1.0 });
  const [mag, setMag] = useState(180);
  const [scene, setScene] = useState<SceneDesc | null>(null);
  const [status, setStatus] = useState("disconnected");
  const [tel, setTel] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [done, setDone] = useState<any>(null);
  const ws = useRef<WebSocket | null>(null);
  const latest = useRef<PoseSample | null>(null);

  useEffect(() => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const s = new WebSocket(`${proto}://${location.host}/ws/playground`);
    ws.current = s;
    s.onopen = () => setStatus("connected");
    s.onclose = () => setStatus("disconnected");
    let lastUi = 0;
    s.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === "scene") { setScene(d.scene); setDone(null); setMsg(d.description); }
      else if (d.type === "frame") {
        latest.current = { pose: d.pose, offset: 0, push: d.push, fell: d.fell };
        const now = performance.now();
        if (now - lastUi > 100) { lastUi = now; setTel(d); }
      } else if (d.type === "done") setDone(d.metrics);
      else if (d.type === "error" || d.type === "stopped") setMsg(`⚠ ${d.message || d.reason}`);
    };
    return () => s.close();
  }, []);

  const send = (o: any) => ws.current?.readyState === 1 && ws.current.send(JSON.stringify(o));
  const source = useMemo(() => () => latest.current, []);
  const start = () => send({ cmd: "start", policy, scenario: sc });
  const dirs: [string, number][] = [["↑ front", 0], ["← left", 90], ["↓ back", 180], ["→ right", 270]];

  return (
    <div className="workspace">
      <div className="main-col">
        <div className="player">
          <RobotView
            scene={scene}
            source={source}
            label={<><div className="vp-title">Playground · live physics</div><div className="vp-sub">MuJoCo stepping in the backend in real time, streamed over WebSocket · <code>{policy}</code></div></>}
            overlay={
              <>
                {tel && (
                  <div className="vp-hud">
                    <div>t <b>{tel.t.toFixed(2)}s</b></div>
                    <div>tilt <b className={tel.tilt > 40 ? "red" : ""}>{tel.tilt.toFixed(1)}°</b></div>
                    <div>x <b>{tel.x.toFixed(2)} m</b></div>
                    <div>vx <b>{tel.vx.toFixed(2)} m/s</b></div>
                    {tel.fell && <div className="red">FALLEN</div>}
                    {Math.hypot(tel.push[0], tel.push[1]) > 1 && <div className="red">PUSH {Math.hypot(tel.push[0], tel.push[1]).toFixed(0)} N</div>}
                  </div>
                )}
                {done && <div className={`vp-verdict ${done.passed ? "pass" : "fail"}`}>{done.passed ? "PASSED" : `FAILED · ${done.failure_reason}`}<span>{done.distance_m} m · peak tilt {Math.min(done.max_tilt_deg, 180).toFixed(0)}°</span></div>}
                {!scene && <div className="vp-empty">Choose conditions and press Start.</div>}
              </>
            }
          />
        </div>
        <p className="muted small">Playground is for manual exploration. It does not replace the autonomous loop; nothing here affects runs, budgets or policies.</p>
      </div>
      <div className="side-col">
        <div className="card">
          <div className="card-title row"><span>Conditions</span><span className={`status-pill ${status === "connected" ? "completed" : "failed"}`}>{status}</span></div>
          <label className="lbl">Policy
            <select className="wide" value={policy} onChange={(e) => setPolicy(e.target.value)}>
              {(pols?.policies || []).filter((p: any) => p.status !== "unverified" || true).map((p: any) => <option key={p.version} value={p.version}>{p.version} ({p.status})</option>)}
            </select>
          </label>
          {([
            ["friction", "Ground friction", 0.05, 2, 0.05],
            ["terrain_roughness_m", "Terrain bumps (m)", 0, 0.08, 0.005],
            ["obstacle_height_m", "Step height (m)", 0, 0.15, 0.005],
            ["payload_kg", "Payload (kg)", 0, 10, 0.5],
            ["motor_strength", "Motor strength", 0.3, 1.3, 0.05],
          ] as [keyof typeof sc, string, number, number, number][]).map(([k, label, min, max, step]) => (
            <label key={k} className="slider">
              <span>{label} <b>{sc[k]}</b></span>
              <input type="range" min={min} max={max} step={step} value={sc[k]} onChange={(e) => setSc({ ...sc, [k]: +e.target.value })} />
            </label>
          ))}
          <div className="row gap">
            <button className="btn primary" onClick={start}>▶ Start</button>
            <button className="btn" onClick={() => send({ cmd: "stop" })}>■ Stop</button>
          </div>
          {msg && <div className="muted small" style={{ marginTop: 8 }}>{msg}</div>}
        </div>
        <div className="card">
          <div className="card-title">Apply a push now</div>
          <label className="slider"><span>Force <b>{mag} N</b> for 0.15 s</span><input type="range" min={20} max={450} step={10} value={mag} onChange={(e) => setMag(+e.target.value)} /></label>
          <div className="dpad">
            {dirs.map(([l, d]) => <button key={d} className={`btn dir-${d}`} onClick={() => send({ cmd: "push", magnitude_n: mag, direction_deg: d, duration_s: 0.15 })}>{l}</button>)}
          </div>
          <p className="muted small">Pushes are validated server-side against the same hard limits as autonomous experiments.</p>
        </div>
      </div>
    </div>
  );
}
