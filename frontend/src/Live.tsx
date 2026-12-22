import { useEffect, useRef, useState } from "react";
import type { Alert, Mode, StreamKind, StreamMsg } from "./types";
import { Badge, Card, Status, hhmm, sevClass, sevTone, type OpenFrames } from "./App";

const KINDS: StreamKind[] = ["log", "alert", "alert_update", "resolved", "enriched"];
const RANK = { LOW: 1, MEDIUM: 2, HIGH: 3 };
type Line = { id: number; ts: string; tag: string; text: string };
type Run = "idle" | "running" | "done" | "error";

export default function Live({ mode, openFrames }: { mode: Mode; openFrames: OpenFrames }) {
  const [speed, setSpeed] = useState(10);
  const [run, setRun] = useState<Run>("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [alerts, setAlerts] = useState<Record<string, Alert>>({});
  const [order, setOrder] = useState<string[]>([]);
  const [flash, setFlash] = useState<Record<string, number>>({}); // alert id -> escalation count (re-keys the animation)
  const es = useRef<EventSource | null>(null);
  const logEnd = useRef<HTMLDivElement>(null);

  const stop = () => { es.current?.close(); es.current = null; };
  useEffect(() => stop, []);
  // Braces matter: scrollIntoView now returns a Promise in Chrome, and React would call a returned value as cleanup.
  useEffect(() => { logEnd.current?.scrollIntoView({ block: "nearest" }); }, [lines]);

  function start() {
    stop();
    setLines([]); setAlerts({}); setOrder([]); setFlash({});
    const src = new EventSource(`/stream?mode=${mode}&speed=${speed}`);
    es.current = src;
    setRun("running");
    const onMsg = (ev: MessageEvent) => {
      const m = JSON.parse(ev.data) as StreamMsg;
      if (m.kind === "done") return;
      const tag = m.kind === "log" ? m.payload.source : m.kind === "enriched" ? m.payload.enrichment_source ?? "rule" : "rule";
      setLines((ls) => [...ls, { id: Number(ev.lastEventId), ts: m.ts, tag, text: m.line.replace(/^\[\w+\] /, "") }]);
      if (m.kind === "log") return;
      const a = m.payload;
      setOrder((o) => (o.includes(a.id) ? o : [...o, a.id]));
      setAlerts((prev) => {
        if (prev[a.id] && RANK[a.severity] > RANK[prev[a.id].severity]) setFlash((f) => ({ ...f, [a.id]: (f[a.id] ?? 0) + 1 }));
        return { ...prev, [a.id]: a };
      });
    };
    KINDS.forEach((k) => src.addEventListener(k, onMsg));
    src.addEventListener("done", () => { stop(); setRun("done"); });
    // The server replays from the start on reconnect, so don't let EventSource retry: stop and offer a restart.
    src.onerror = () => { stop(); setRun((r) => (r === "running" ? "error" : r)); };
  }

  const shown = [...order].reverse().map((id) => alerts[id]); // newest alert first
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <button onClick={start} className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-500">
          {run === "idle" ? "Start replay" : "Restart replay"}
        </button>
        <div className="flex rounded-lg border border-slate-700 p-0.5 text-xs">
          {[1, 10, 60].map((s) => (
            <button key={s} onClick={() => setSpeed(s)}
              className={`rounded-md px-3 py-1.5 ${speed === s ? "bg-slate-700 text-white" : "text-slate-400"}`}>{s}x</button>
          ))}
        </div>
        <span className="text-xs text-slate-500">
          {run === "running" && "Replaying… (speed applies on restart)"}
          {run === "done" && "Replay finished."}
          {run === "error" && <span className="text-red-400">Connection lost. Restart the replay.</span>}
        </span>
      </div>

      <div className="grid gap-4 lg:grid-cols-5">
        <div className="lg:col-span-2">
        <Card title={`Log (${lines.length})`}>
          <div className="h-[28rem] overflow-y-auto p-2 font-mono text-xs lg:h-[34rem]">
            <Status empty={!lines.length} emptyText={run === "idle" ? "Press Start replay to stream the day." : "Waiting for events…"} />
            {lines.map((l) => (
              <div key={l.id} className="flex items-start gap-2 border-b border-slate-800/60 py-1">
                <span className="text-slate-500">{hhmm(l.ts)}</span>
                <Badge tone={l.tag === "rule" ? "red" : l.tag === "llm" ? "violet" : "slate"}>{l.tag}</Badge>
                <span className="text-slate-300">{l.text}</span>
              </div>
            ))}
            <div ref={logEnd} />
          </div>
        </Card>
        </div>
        <div className="lg:col-span-3">
          <Card title={`Alerts (${shown.length})`}>
            <div className="flex h-[28rem] flex-col gap-2 overflow-y-auto p-2 lg:h-[34rem]">
              <Status empty={!shown.length} emptyText="No alerts yet." />
              {shown.map((a) => <AlertCard key={`${a.id}-${flash[a.id] ?? 0}`} a={a} escalated={!!flash[a.id]} openFrames={openFrames} />)}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

export function AlertCard({ a, escalated, openFrames }: { a: Alert; escalated?: boolean; openFrames?: OpenFrames }) {
  const canOpen = !!openFrames && a.frame_ids.length > 0;
  return (
    <button disabled={!canOpen} onClick={() => openFrames?.(a.frame_ids, `${a.rule_id} (${a.id})`)}
      className={`w-full rounded-lg border p-3 text-left transition ${sevClass(a.severity)} ${escalated ? "escalate" : ""} ${canOpen ? "cursor-pointer hover:brightness-125" : "cursor-default"} ${a.status === "resolved" ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={sevTone(a.severity)}>{a.severity}</Badge>
        <span className="font-semibold text-slate-100">{a.message}</span>
        <span className="ml-auto font-mono text-xs text-slate-400">{hhmm(a.first_ts)}{a.last_ts !== a.first_ts && `–${hhmm(a.last_ts)}`}</span>
      </div>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <Badge>{a.rule_id}</Badge>
        {a.status === "resolved" && <Badge tone="green">resolved</Badge>}
        {!!a.unverified && <Badge tone="amber">unverified</Badge>}
        {!!a.action_guarded && <Badge tone="cyan">action guarded</Badge>}
        {a.enrichment_source && <Badge tone="violet">{a.enrichment_model ?? a.enrichment_source}</Badge>}
        {a.occurrences > 1 && <Badge>×{a.occurrences}</Badge>}
      </div>
      {a.explanation && <p className="mt-2 text-sm text-slate-300">{a.explanation}</p>}
      {a.suggested_action && <p className="mt-1 text-sm text-cyan-200">→ {a.suggested_action}</p>}
      <p className="mt-1 text-xs text-slate-500">
        {a.zone ?? "—"}{a.entity_id && ` · ${a.entity_id}`}{" · "}
        {a.frame_ids.length ? `${a.frame_ids.length} frame(s)${canOpen ? ", click to open" : ""}` : "drone alert, no frames"}
      </p>
    </button>
  );
}
