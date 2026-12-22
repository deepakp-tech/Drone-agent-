// Local replay of GET /events: play/pause, step, live speed, seek. Everything shown is derived from events[0..idx).
import { useEffect, useMemo, useState } from "react";
import type { Alert, AlertContext, Ev, Mode, Telemetry } from "./types";
import { RANK, hhmm, useLoad } from "./ui";

const MAX_GAP_MS = 2000; // same cap as /stream: a quiet stretch never stalls the replay longer than this
export const KEY_MOMENTS = ["11:55", "14:00", "22:55", "23:00", "00:01", "01:30", "02:10"];

/** Minutes since 05:00 local (ops day start), so 00:01 sorts after 23:00. */
export function opsMin(iso: string): number {
  const [h, m] = hhmm(iso).split(":").map(Number);
  return (h * 60 + m - 300 + 1440) % 1440;
}

export type LogEntry = { i: number; ev: Exclude<Ev, { kind: "telemetry" | "enriched" }>; escalated: boolean };
export type AlertEv = Extract<Ev, { payload: Alert }> & { escalated: boolean };
const ms = (iso: string) => new Date(iso).getTime();

export function usePlayer(mode: Mode) {
  const load = useLoad<Ev[]>(`/events?mode=${mode}`);
  const evs = useMemo(() => load.data ?? [], [load.data]);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(60);

  useEffect(() => { setIdx(0); setPlaying(false); }, [mode]);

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
    seekMs,
    jump: (moment: string) => { const [h, m] = moment.split(":").map(Number); const t = (h * 60 + m - 300 + 1440) % 1440; setIdx(evs.filter((e) => opsMin(e.ts) <= t).length); },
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
  const zoneSeen: Record<string, string> = {}; // last airborne telemetry per zone (telemetry is throttled: approximate)
  let telemetry: Telemetry | null = null;
  evs.slice(0, idx).forEach((ev, i) => {
    if (ev.kind === "telemetry") {
      telemetry = ev.payload;
      if (ev.payload.state === "patrolling" || ev.payload.state === "returning") zoneSeen[ev.payload.zone] = ev.ts;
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
  return { alerts, order, escalatedAt, history, context, log, zoneSeen, telemetry: telemetry as Telemetry | null, now: idx ? evs[idx - 1].ts : null };
}
