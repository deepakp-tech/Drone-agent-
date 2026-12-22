import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Alert, FrameRow, Mode } from "./types";
import { Badge, Card, Status, TZ, hhmm, useLoad, type Focus } from "./App";

const OBJECTS = ["", "person", "vehicle", "truck", "van", "car", "package"];
const empty = { object: "", color: "", zone: "", from: "", to: "", q: "" };

/** datetime-local value (property-local wall time) -> ISO with the property offset (Asia/Kolkata is fixed +05:30). */
const toIso = (v: string) => (v ? `${v}:00+05:30` : "");
const hourOf = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit" }) + ":00";

export default function Explorer({ mode, focus, clearFocus }: { mode: Mode; focus: Focus; clearFocus: () => void }) {
  const [form, setForm] = useState(empty);
  const [applied, setApplied] = useState(empty);
  const params = new URLSearchParams({ mode });
  Object.entries(applied).forEach(([k, v]) => v && params.set(k, k === "from" || k === "to" ? toIso(v) : v));
  const frames = useLoad<FrameRow[]>(`/frames?${params}`);
  const all = useLoad<FrameRow[]>(`/frames?mode=${mode}`); // unfiltered, for the zone and color pickers
  const alerts = useLoad<Alert[]>(`/alerts?mode=${mode}`);

  const rows = (frames.data ?? []).filter((r) => !focus || focus.ids.includes(r.frame_id));
  const distinct = (k: "zone" | "color") => [...new Set((all.data ?? []).map((r) => r[k]).filter(Boolean))] as string[];
  const hours = [...new Set(rows.map((r) => hourOf(r.ts)))]; // rows are time-ordered, so hours are too (across midnight)
  const chart = hours.map((h) => ({ hour: h, frames: new Set(rows.filter((r) => hourOf(r.ts) === h).map((r) => r.frame_id)).size }));
  const alertHours = new Set((alerts.data ?? []).map((a) => hourOf(a.first_ts)).filter((h) => hours.includes(h)));
  const set = (k: keyof typeof empty) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const input = "rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm";

  return (
    <div className="flex flex-col gap-4">
      <form onSubmit={(e) => { e.preventDefault(); setApplied(form); }}
        className="grid grid-cols-2 gap-2 rounded-xl border border-slate-800 bg-slate-900/50 p-3 md:grid-cols-4 xl:grid-cols-7">
        <select className={input} value={form.object} onChange={set("object")}>
          {OBJECTS.map((o) => <option key={o} value={o}>{o || "any object"}</option>)}
        </select>
        <select className={input} value={form.color} onChange={set("color")}>
          {["", ...distinct("color")].map((c) => <option key={c} value={c}>{c || "any color"}</option>)}
        </select>
        <select className={input} value={form.zone} onChange={set("zone")}>
          {["", ...distinct("zone")].map((z) => <option key={z} value={z}>{z || "any zone"}</option>)}
        </select>
        <input className={input} type="datetime-local" title="From (property time)" value={form.from} onChange={set("from")} />
        <input className={input} type="datetime-local" title="To (property time)" value={form.to} onChange={set("to")} />
        <input className={input} placeholder="Text search…" value={form.q} onChange={set("q")} />
        <div className="col-span-2 flex gap-2 md:col-span-1">
          <button className="flex-1 rounded-md bg-cyan-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-cyan-500">Filter</button>
          <button type="button" onClick={() => { setForm(empty); setApplied(empty); clearFocus(); }}
            className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300">Reset</button>
        </div>
      </form>

      {focus && (
        <div className="flex items-center gap-2 text-sm text-slate-300">
          Showing frames for <Badge tone="cyan">{focus.label}</Badge>
          <button onClick={clearFocus} className="text-xs text-cyan-300 underline">show all</button>
        </div>
      )}

      <Card title="Activity by hour" right={<span className="text-[10px] text-red-400">┆ hour with a new alert</span>}>
        <div className="h-48 p-2">
          {chart.length ? (
            <ResponsiveContainer>
              <BarChart data={chart}>
                <CartesianGrid stroke="#1e293b" vertical={false} />
                <XAxis dataKey="hour" stroke="#64748b" fontSize={11} />
                <YAxis allowDecimals={false} stroke="#64748b" fontSize={11} width={28} />
                <Tooltip contentStyle={{ background: "#0f172a", border: "1px solid #334155" }} cursor={{ fill: "#1e293b" }} />
                {[...alertHours].map((h) => <ReferenceLine key={h} x={h} stroke="#ef4444" strokeDasharray="3 3" />)}
                <Bar dataKey="frames" fill="#22d3ee" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <Status loading={frames.loading} error={frames.error} empty emptyText="No frames to chart." />}
        </div>
      </Card>

      <Card title={`Frames (${new Set(rows.map((r) => r.frame_id)).size})`}>
        <div className="overflow-x-auto">
          <Status loading={frames.loading} error={frames.error} empty={!rows.length} emptyText="No frames match these filters." />
          {!!rows.length && !frames.loading && (
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-slate-500 uppercase">
                <tr>{["Time", "Frame", "Zone", "Object", "Entity"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={`${r.frame_id}-${i}`} className="border-t border-slate-800/70 hover:bg-slate-800/40">
                    <td className="px-3 py-1.5 font-mono text-slate-400">{hhmm(r.ts)}</td>
                    <td className="px-3 py-1.5 font-mono text-cyan-300">{r.frame_id}</td>
                    <td className="px-3 py-1.5">{r.zone ?? "—"}</td>
                    <td className="px-3 py-1.5">{[r.color, r.make, r.model, r.subtype ?? r.type].filter(Boolean).join(" ")}
                      {r.action !== "unknown" && <span className="text-slate-500"> · {r.action}</span>}</td>
                    <td className="px-3 py-1.5 font-mono text-xs text-slate-400">{r.entity_id ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>
    </div>
  );
}
