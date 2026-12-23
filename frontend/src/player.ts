// Local replay of GET /events: play/pause, step, live speed, seek. Everything shown is derived from events[0..idx).
import { useEffect, useMemo, useState } from "react";
import type { Alert, AlertContext, Ev, Feed, Mode, Telemetry } from "./types";
import { RANK, hhmm, useLoad } from "./ui";

const MAX_GAP_MS = 2000; // same cap as /stream: a quiet stretch never stalls the replay longer than this
export const KEY_MOMENTS = ["11:55", "14:00", "22:55", "23:00", "00:01", "01:30", "02:10"];

/** Minutes since 05:00 local (ops day start), so 00:01 sorts after 23:00. */
export function opsMin(iso: string): number {
  return opsOf(hhmm(iso));
}
/** Same, from local "HH:MM". */
export function opsOf(moment: string): number {
  const [h, m] = moment.split(":").map(Number);
  return (h * 60 + m - 300 + 1440) % 1440;
}

export type LogEntry = { i: number; ev: Exclude<Ev, { kind: "telemetry" | "enriched" }>; escalated: boolean };
export type AlertEv = Extract<Ev, { payload: Alert }> & { escalated: boolean };
const ms = (iso: string) => new Date(iso).getTime();

export function usePlayer(mode: Mode, feed: Feed) {
  const load = useLoad<Ev[]>(`/events?mode=${mode}&feed=${feed}`);
  const evs = useMemo(() => load.data ?? [], [load.data]);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(60);

  useEffect(() => { setIdx(0); setPlaying(false); }, [mode, feed]);
  useEffect(() => setSpeed(feed === "clip" ? 1 : 60), [feed]); // the clip is 24 s: real time keeps the video in step

  useEffect(() => {
    if (!playing) return;
    if (idx >= evs.length) { setPlaying(false); return; }
    const t = setTimeout(() => setIdx((i) => i + 1), delayMs(evs, idx, speed));
    return () => clearTimeout(t);
  }, [playing, idx, speed, evs]);

  const state = useMemo(() => derive(evs, idx), [evs, idx]);
  const done = evs.length > 0 && idx >= evs.length;
  const seekMs = (t: number) => setIdx(evs.filter((e) => ms(e.ts) <= t).length);
  return {
    ...state, evs, idx, playing, speed, done, loading: load.loading, error: load.error, setSpeed,
    toggle: () => { if (done) setIdx(0); setPlaying((p) => done || !p); },
    restart: () => { setIdx(0); setPlaying(true); },
    step: () => { setPlaying(false); const j = evs.findIndex((e, i) => i >= idx && e.kind !== "telemetry"); setIdx(j < 0 ? evs.length : j + 1); },
    back: () => { setPlaying(false); let j = idx - 2; while (j >= 0 && evs[j].kind === "telemetry") j--; setIdx(j + 1); },
    seekMs,
    jump: (moment: string) => { const t = opsOf(moment); setIdx(evs.filter((e) => opsMin(e.ts) <= t).length); },
  };
}
export type Player = ReturnType<typeof usePlayer>;

/** Spread a segment (between non-telemetry events) proportionally, capping the whole segment at MAX_GAP_MS. */
function delayMs(evs: Ev[], i: number, speed: number): number {
  if (i === 0) return 0;
  let a = i - 1; while (a > 0 && evs[a].kind === "telemetry") a--;
  let b = i; while (b < evs.length - 1 && evs[b].kind === "telemetry") b++;
  const seg = (ms(evs[b].ts) - ms(evs[a].ts)) / speed;
  const f = seg > MAX_GAP_MS ? MAX_GAP_MS / seg : 1;
  return ((ms(evs[i].ts) - ms(evs[i - 1].ts)) / speed) * f;
}

function derive(evs: Ev[], idx: number) {
  const alerts: Record<string, Alert> = {};
  const order: string[] = [];
  const escalatedAt: Record<string, number> = {};
  const history: Record<string, AlertEv[]> = {}; // every event per alert id, for the detail timeline
  const context: Record<string, AlertContext> = {}; // latest "why it fired" per alert id
  const log: LogEntry[] = [];
  let telemetry: Telemetry | null = null;
  evs.slice(0, idx).forEach((ev, i) => {
    if (ev.kind === "telemetry") {
      telemetry = ev.payload;
      return;
    }
    if (ev.kind === "log") { log.push({ i, ev, escalated: false }); return; }
    const a = ev.payload, prev = alerts[a.id];
    const escalated = !!prev && RANK[a.severity] > RANK[prev.severity];
    if (escalated) escalatedAt[a.id] = i;
    if (!prev) order.push(a.id);
    alerts[a.id] = a;
    (history[a.id] ??= []).push({ ...ev, escalated });
    if (ev.context) context[a.id] = ev.context;
    if (ev.kind !== "enriched") log.push({ i, ev, escalated });
  });
  return { alerts, order, escalatedAt, history, context, log, telemetry: telemetry as Telemetry | null, now: idx ? evs[idx - 1].ts : null };
}
