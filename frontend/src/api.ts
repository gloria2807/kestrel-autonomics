import { useEffect, useRef, useState } from "react";
import type { KEvent, Trace } from "./types";

export async function api<T = any>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new Error(msg);
  }
  return r.json();
}

export const post = <T = any>(path: string, body: unknown) =>
  api<T>(path, { method: "POST", body: JSON.stringify(body) });

const traceCache = new Map<string, Promise<Trace>>();
export function loadTrace(path: string): Promise<Trace> {
  if (!traceCache.has(path)) traceCache.set(path, api<Trace>(`/api/traces/${path}`));
  return traceCache.get(path)!;
}

export function usePoll<T>(path: string | null, ms = 2000): [T | null, string | null, () => void] {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) {
      setData(null);
      return;
    }
    let alive = true;
    const go = () =>
      api<T>(path)
        .then((d) => alive && (setData(d), setErr(null)))
        .catch((e) => alive && setErr(String(e.message || e)));
    go();
    const h = setInterval(go, ms);
    return () => {
      alive = false;
      clearInterval(h);
    };
  }, [path, ms, tick]);
  return [data, err, () => setTick((t) => t + 1)];
}

/** Server-Sent Events: every backend audit event as it is written. */
export function useEventStream(onEvent: (e: KEvent) => void) {
  const cb = useRef(onEvent);
  cb.current = onEvent;
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    let es: EventSource | null = null;
    let lastId = 0;
    let closed = false;
    const open = () => {
      es = new EventSource(`/api/events/stream?after=${lastId}`);
      es.onopen = () => setConnected(true);
      es.onmessage = (m) => {
        const e = JSON.parse(m.data) as KEvent;
        lastId = Math.max(lastId, e.id);
        cb.current(e);
      };
      es.onerror = () => {
        setConnected(false);
        es?.close();
        if (!closed) setTimeout(open, 1500);
      };
    };
    open();
    return () => {
      closed = true;
      es?.close();
    };
  }, []);
  return connected;
}
