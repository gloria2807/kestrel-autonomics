import { TracePlayer } from "../components/common";
import { DualPlayer } from "./Recovery";

/**
 * Full-window replay of recorded physics, for presentations and the demo video.
 *   /?cinema=1&a=<trace path>[&b=<trace path>]&title=...&la=...&lb=...[&cam=near]
 * Frames come from the recorded MuJoCo trace files; nothing is animated independently of them.
 */
export default function Cinema() {
  const q = new URLSearchParams(location.search);
  const a = q.get("a");
  const b = q.get("b");
  const title = q.get("title") || "";
  return (
    <div className="cinema">
      <div className="cinema-head">
        <span className="brand-mark">
          <svg width="16" height="16" viewBox="0 0 24 24"><path d="M2 14 L12 4 L22 14 L16 12 L12 20 L8 12 Z" fill="#fff" /><circle cx="18.5" cy="18.5" r="2.5" fill="#2bd98a" /></svg>
        </span>
        <span className="cinema-title">{title}</span>
        <span className="cinema-tag">Replay of recorded MuJoCo physics</span>
      </div>
      {b ? (
        <DualPlayer a={a} b={b} la={q.get("la") || "Original controller"} lb={q.get("lb") || "Kestrel's fix"} />
      ) : (
        <TracePlayer path={a} title={q.get("la") || title} />
      )}
    </div>
  );
}
