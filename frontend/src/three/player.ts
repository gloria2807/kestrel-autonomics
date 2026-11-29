import { useEffect, useRef, useState } from "react";
import type { Trace } from "../types";
import type { PoseSource } from "./RobotView";

export function frameAt(frames: number[][], t: number): number {
  let lo = 0, hi = frames.length - 1;
  if (hi < 0) return 0;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid][0] <= t) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/** A playback clock (real-time by default) driving one or more recorded traces. */
export function useClock(duration: number, playing: boolean, speed = 1, loop = true) {
  const tRef = useRef(0);
  const [t, setT] = useState(0);
  const last = useRef<number | null>(null);
  useEffect(() => {
    let raf = 0;
    let lastUi = 0;
    const step = (now: number) => {
      if (last.current == null) last.current = now;
      const dt = (now - last.current) / 1000;
      last.current = now;
      if (playing && duration > 0) {
        tRef.current += dt * speed;
        if (tRef.current > duration + 0.6) tRef.current = loop ? 0 : duration;
      }
      if (now - lastUi > 66) {
        lastUi = now;
        setT(tRef.current);
      }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(raf);
      last.current = null;
    };
  }, [playing, speed, duration, loop]);
  const seek = (v: number) => {
    tRef.current = v;
    setT(v);
  };
  return { t, tRef, seek };
}

export function traceSource(trace: Trace | null, tRef: React.MutableRefObject<number>): PoseSource {
  return () => {
    if (!trace || !trace.frames.length) return null;
    const i = frameAt(trace.frames, tRef.current);
    const tel = trace.telemetry[i];
    const fall = trace.metrics.fall_time_s;
    return { pose: trace.frames[i], offset: 1, push: tel?.push, fell: fall != null && tRef.current >= fall };
  };
}

export function traceDuration(trace: Trace | null) {
  if (!trace || !trace.frames.length) return 0;
  return trace.frames[trace.frames.length - 1][0];
}
