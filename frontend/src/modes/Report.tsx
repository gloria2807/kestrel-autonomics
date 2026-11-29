import { useEffect, useMemo, useState } from "react";
import { api, usePoll } from "../api";
import { TrainingChart, fmtPct } from "../components/common";
import type { Run } from "../types";

function Section({ n, title, sub, children }: { n: number; title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="doc-section">
      <div className="doc-section-head">
        <span className="doc-num">{String(n).padStart(2, "0")}</span>
        <div>
          <h2>{title}</h2>
          {sub && <p className="muted">{sub}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

function Figure({ label, before, after, note, good }: { label: string; before: string; after?: string; note?: string; good?: boolean | null }) {
  return (
    <div className="figure">
      <div className="figure-label">{label}</div>
      <div className="figure-row">
        <span className={after != null ? "figure-before" : "figure-value"}>{before}</span>
        {after != null && (
          <>
            <span className="figure-arrow">→</span>
            <span className={`figure-value ${good === true ? "up" : good === false ? "down" : ""}`}>{after}</span>
          </>
        )}
      </div>
      {note && <div className="figure-note">{note}</div>}
    </div>
  );
}

/** Severity bar: green = survives, red = fails, grey = between the last pass and first fail. */
function BoundaryBar({ pass, fail, robust }: { pass: number; fail: number | null; robust: boolean }) {
  const p = Math.max(0, Math.min(1, pass)) * 100;
  const f = fail == null ? 100 : Math.max(0, Math.min(1, fail)) * 100;
  return (
    <div className="bbar" title={robust ? "Robust across the whole allowed range" : `survives to ${p.toFixed(0)}% of max severity, fails from ${f.toFixed(0)}%`}>
      <div className="bbar-pass" style={{ width: `${robust ? 100 : p}%` }} />
      {!robust && <div className="bbar-gap" style={{ left: `${p}%`, width: `${Math.max(0, f - p)}%` }} />}
      {!robust && fail != null && <div className="bbar-fail" style={{ left: `${f}%`, width: `${100 - f}%` }} />}
    </div>
  );
}

const CHECK_LABEL: Record<string, string> = {
  failure_suite_improvement: "Fixes the failures it was trained on",
  nominal_no_degradation: "No loss of normal walking performance",
  regression_suite: "Still passes what the baseline passed",
  no_invalid_states: "Physics stays valid (no NaN states)",
};
const SUITE_LABEL: Record<string, string> = {
  target: "Discovered failures",
  variants: "Same failures, new start states",
  nominal: "Normal conditions",
  regression: "Previously passing",
  holdout: "Fresh held-out scenarios",
};

export default function Report({ runId, setRunId }: { runId: string | null; setRunId: (id: string) => void }) {
  const [runs] = usePoll<Run[]>("/api/runs", 5000);
  const done = (runs || []).filter((r) => r.report_path);
  const rid = runId && done.find((r) => r.id === runId) ? runId : done[0]?.id || null;
  const [rep, setRep] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!rid) return;
    setRep(null);
    setErr(null);
    api(`/api/runs/${rid}/report`).then(setRep).catch((e) => setErr(e.message));
  }, [rid]);

  const weaknesses = useMemo(() => {
    const m = new Map<string, { scenario: string; reason: string; count: number; sources: Set<string> }>();
    for (const w of rep?.remaining_weaknesses || []) {
      const k = `${w.scenario}|${w.reason}`;
      const e = m.get(k) || { scenario: w.scenario, reason: w.reason, count: 0, sources: new Set<string>() };
      e.count++;
      e.sources.add(String(w.source).replace("verification:", "").replace(" (beyond envelope, not targeted)", " · not targeted"));
      m.set(k, e);
    }
    return [...m.values()].sort((a, b) => b.count - a.count);
  }, [rep]);

  if (!done.length) return <div className="card pad">No reports yet. Complete an Autopilot or Break It run to generate a readiness report.</div>;

  const ver = rep?.verification?.find((v: any) => v.passed) || rep?.verification?.[rep.verification.length - 1];
  const suites = ver?.suites || {};
  const promoted = !!rep?.decision?.promoted;
  const tone = rep?.mode === "break" ? "neutral" : promoted ? "pass" : "fail";
  const reg = suites.regression;
  const nom = suites.nominal;
  const train = rep?.training?.[rep.training.length - 1];
  const trainFirst = train?.curve?.[0];
  const trainLast = train?.curve?.[train?.curve?.length - 1];

  return (
    <div className="report doc">
      <div className="doc-toolbar no-print">
        <div className="doc-eyebrow">Readiness report</div>
        <div className="row gap">
          <select value={rid || ""} onChange={(e) => setRunId(e.target.value)}>
            {done.map((r) => (
              <option key={r.id} value={r.id}>{r.id} · {r.mode} · {r.status}</option>
            ))}
          </select>
          <button className="btn sm" onClick={() => window.print()}>Print / PDF</button>
          {rid && <a className="btn sm" href={`/api/runs/${rid}/report?format=md`} target="_blank" rel="noreferrer">Markdown</a>}
          {rid && <a className="btn sm" href={`/api/runs/${rid}/report`} target="_blank" rel="noreferrer">JSON</a>}
        </div>
      </div>
      {err && <div className="error-box">{err}</div>}
      {!rep && !err && <div className="muted pad">Loading report…</div>}
      {rep && (
        <>
          <header className={`doc-hero ${tone}`}>
            <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
              <div>
                <span className={`verdict-pill ${tone}`}>
                  {rep.mode === "break" ? "Stress test only" : promoted ? "Verified · promoted" : "Not promoted · baseline kept"}
                </span>
                <h1>{rep.headline.replace(/->/g, "→")}</h1>
              </div>
            </div>
            <dl className="meta">
              <div><dt>Run</dt><dd><code>{rep.run_id}</code></dd></div>
              <div><dt>Generated</dt><dd>{new Date(rep.generated_at * 1000).toLocaleString()}</dd></div>
              <div><dt>Duration</dt><dd>{Math.floor(rep.duration_s / 60)} min {Math.round(rep.duration_s % 60)} s</dd></div>
              <div><dt>Status</dt><dd>{rep.status}</dd></div>
              <div><dt>Active policy</dt><dd><code>{rep.decision.active_policy}</code></dd></div>
            </dl>
          </header>

          {ver && (
            <div className="figures">
              <Figure label="Failure scenarios passed" before={fmtPct(ver.failure_suite.baseline_pass_rate)} after={fmtPct(ver.failure_suite.candidate_pass_rate)}
                good={ver.failure_suite.candidate_pass_rate > ver.failure_suite.baseline_pass_rate} note={`${ver.failure_suite.n} paired runs · baseline → candidate`} />
              <Figure label="Previously passing kept" before={reg ? `${reg.n - reg.broken}/${reg.n}` : "—"} note={reg ? `${reg.broken} regressions` : "no regression suite"} />
              <Figure label="Normal walking distance" before={nom ? `${nom.baseline_mean_distance} m` : "—"} after={nom ? `${nom.candidate_mean_distance} m` : undefined}
                good={nom ? nom.candidate_mean_distance >= nom.baseline_mean_distance * 0.85 : null} note="mean over nominal runs" />
              <Figure label="Held-out scenarios" before={fmtPct(suites.holdout?.baseline_pass_rate)} after={fmtPct(suites.holdout?.candidate_pass_rate)}
                good={suites.holdout ? suites.holdout.candidate_pass_rate >= suites.holdout.baseline_pass_rate : null}
                note={suites.holdout ? `${suites.holdout.fixed} fixed · ${suites.holdout.broken} broken` : "not run"} />
            </div>
          )}

          <Section n={1} title="Robot and baseline" sub={rep.robot.task}>
            <div className="kv-grid">
              <div><span>Robot</span><b>{rep.robot.name} · {rep.robot.dof} DOF · {rep.robot.physics}</b></div>
              <div><span>Baseline policy</span><b><code>{rep.baseline.version}</code> (immutable)</b></div>
              <div><span>Baseline sha256</span><b><code className="hash">{rep.baseline.sha256}</code></b></div>
              <div><span>Nominal pass rate</span><b>{fmtPct(rep.baseline.nominal_pass_rate)} · {rep.baseline.nominal_mean_distance_m} m · peak tilt {rep.baseline.nominal_mean_max_tilt_deg}°</b></div>
            </div>
          </Section>

          <Section n={2} title="Where the baseline breaks"
            sub={`${rep.search.experiments} autonomous experiments found ${rep.search.failures} failures. Baseline push recovery: ${fmtPct(rep.search.baseline_recovery.rate)} (${rep.search.baseline_recovery.recovered}/${rep.search.baseline_recovery.pushes}).`}>
            <div className="reason-chips">
              {Object.entries(rep.search.failure_reasons).map(([k, v]: any) => (
                <span key={k} className="chip">{k.replace("_", " ")} <b>{v}</b></span>
              ))}
            </div>
            <table className="tbl doc-tbl">
              <thead>
                <tr><th>Disturbance</th><th style={{ width: "34%" }}>Severity range (0 → max allowed)</th><th>Survives up to</th><th>Fails from</th></tr>
              </thead>
              <tbody>
                {Object.entries(rep.search.boundaries || {}).map(([k, b]: any) => (
                  <tr key={k}>
                    <td className="strong">{k.replace("_", " ")}</td>
                    <td><BoundaryBar pass={b.max_pass_severity} fail={b.min_fail_severity} robust={b.robust_within_limits} /></td>
                    <td>{b.max_pass_physical || "—"}</td>
                    <td className={b.min_fail_physical ? "red" : "green"}>{b.min_fail_physical || (b.robust_within_limits ? "never (robust)" : "unresolved")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="legend" style={{ marginTop: 8 }}>
              <span className="sw" style={{ background: "var(--brand)" }} /> survives <span className="sw" style={{ background: "var(--paper-3)" }} /> boundary <span className="sw red" /> fails
            </div>
          </Section>

          {rep.mode !== "break" && (
            <Section n={3} title="Training"
              sub={train ? `PPO fine-tuning of a feedback residual on the CPG gait, started from the baseline. ${rep.training.length} attempt(s).` : "No training was performed."}>
              {rep.training.map((t: any) => (
                <div key={t.attempt} className="train-block">
                  <div className="kv-grid four">
                    <div><span>Candidate</span><b><code>{t.policy_version}</code></b></div>
                    <div><span>PPO steps</span><b>{(t.result?.timesteps || 0).toLocaleString()}</b></div>
                    <div><span>Wall time</span><b>{t.result?.wall_s}s · {t.result?.n_envs} envs</b></div>
                    <div><span>Rollout fall rate</span><b>{fmtPct(t.curve?.[0]?.fall_rate)} → {fmtPct(t.curve?.[t.curve.length - 1]?.fall_rate)}</b></div>
                  </div>
                  <TrainingChart progress={t.curve} />
                </div>
              ))}
              {trainFirst && trainLast && (
                <p className="muted small">Training statistics are reported for transparency only. The promotion decision below uses independent simulation outcomes, never training reward.</p>
              )}
            </Section>
          )}

          {rep.verification.map((v: any) => (
            <Section key={v.attempt} n={4} title={`Independent verification · attempt ${v.attempt}`}
              sub={`${v.candidate} against ${v.baseline} on identical, seeded scenarios.`}>
              <div className="gate">
                {v.checks.map((c: any) => (
                  <div key={c.name} className={`gate-row ${c.passed ? "ok" : "no"}`}>
                    <span className="gate-icon">{c.passed ? "✓" : "✕"}</span>
                    <div>
                      <div className="strong">{CHECK_LABEL[c.name] || c.name}</div>
                      <div className="muted small">{c.detail.replace(/->/g, "→")}</div>
                    </div>
                  </div>
                ))}
                <div className={`gate-verdict ${v.passed ? "ok" : "no"}`}>{v.passed ? "Gate passed" : "Gate failed"}</div>
              </div>
              <table className="tbl doc-tbl">
                <thead>
                  <tr><th>Suite</th><th>Runs</th><th>Baseline</th><th>Candidate</th><th>Change</th><th>Fixed</th><th>Broken</th><th>McNemar p</th></tr>
                </thead>
                <tbody>
                  {Object.entries(v.suites).map(([k, s]: any) => {
                    const d = (s.candidate_pass_rate - s.baseline_pass_rate) * 100;
                    return (
                      <tr key={k}>
                        <td className="strong">{SUITE_LABEL[k] || k}</td>
                        <td>{s.n}</td>
                        <td>{fmtPct(s.baseline_pass_rate)}</td>
                        <td>{fmtPct(s.candidate_pass_rate)}</td>
                        <td><span className={`delta ${d > 0 ? "up" : d < 0 ? "down" : ""}`}>{d > 0 ? "+" : ""}{Math.round(d)} pts</span></td>
                        <td>{s.fixed}</td>
                        <td className={s.broken ? "red" : ""}>{s.broken}</td>
                        <td className="muted">{s.mcnemar_p}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Section>
          ))}

          <Section n={5} title="Remaining weaknesses"
            sub="Scenarios the active policy still fails, grouped. Kestrel does not claim reliability outside the scenarios it tested.">
            {!weaknesses.length && <div className="muted">None observed in the evaluated scenarios.</div>}
            <div className="weak-list">
              {weaknesses.slice(0, 24).map((w) => (
                <div className="weak" key={w.scenario + w.reason}>
                  <span className="weak-desc">{w.scenario}</span>
                  <span className="chip red">{w.reason.replace("_", " ")}</span>
                  <span className="muted small">{w.count}× · {[...w.sources].join(", ")}</span>
                </div>
              ))}
            </div>
            {weaknesses.length > 24 && <div className="muted small">+ {weaknesses.length - 24} more in the JSON report</div>}
          </Section>

          <Section n={6} title="Traceability" sub={`${rep.audit_events} audit events recorded. Every number above comes from persisted experiment records.`}>
            <div className="kv-grid">
              <div><span>Simulations per policy</span><b>{Object.entries(rep.policy_versions_used).map(([k, v]) => `${k}: ${v}`).join(" · ")}</b></div>
              <div><span>Simulations by kind</span><b>{Object.entries(rep.experiment_counts).map(([k, v]) => `${k.replace("verify_", "verify:")} ${v}`).join(" · ")}</b></div>
              <div><span>Decision</span><b>{rep.decision.promoted ? `Promoted ${rep.decision.promoted}` : "No promotion"} · baseline preserved</b></div>
              <div><span>Budget</span><b>{rep.config.max_experiments} experiments · {rep.config.training_timesteps.toLocaleString()} steps × {rep.config.max_training_attempts} attempts · gate +{Math.round(rep.config.min_improvement * 100)} pts</b></div>
            </div>
          </Section>
        </>
      )}
    </div>
  );
}
