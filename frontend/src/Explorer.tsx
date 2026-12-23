import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Search, X } from "lucide-react";
import type { Alert, Feed, FrameRow, Mode } from "./types";
import type { Focus } from "./App";
import { Badge, Card, Empty, ErrorNote, ICON, ICON_BTN, Skeleton, TZ, Zone, hhmm, pretty, tok, useLoad, useTheme } from "./ui";

const OBJECTS = ["", "person", "vehicle", "truck", "van", "car", "package"];
const empty = { object: "", color: "", zone: "", from: "", to: "", q: "" };

/** datetime-local value (property-local wall time) -> ISO with the property offset (Asia/Kolkata is fixed +05:30). */
const toIso = (v: string) => (v ? `${v}:00+05:30` : "");
const hourOf = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit" }) + ":00";

export default function Explorer({ mode, feed, focus, clearFocus }: { mode: Mode; feed: Feed; focus: Focus; clearFocus: () => void }) {
  useTheme(); // re-render on theme change so tok() re-reads the chart colors
  const [form, setForm] = useState(empty);
  const [applied, setApplied] = useState(empty);
  const params = new URLSearchParams({ mode, feed });
  Object.entries(applied).forEach(([k, v]) => v && params.set(k, k === "from" || k === "to" ? toIso(v) : v));
  const frames = useLoad<FrameRow[]>(`/frames?${params}`);
  const all = useLoad<FrameRow[]>(`/frames?mode=${mode}&feed=${feed}`); // unfiltered, for the zone and color pickers
  const alerts = useLoad<Alert[]>(`/alerts?mode=${mode}&feed=${feed}`);

  const rows = (frames.data ?? []).filter((r) => !focus || focus.ids.includes(r.frame_id));
  const distinct = (k: "zone" | "color") => [...new Set((all.data ?? []).map((r) => r[k]).filter(Boolean))] as string[];
  const hours = [...new Set(rows.map((r) => hourOf(r.ts)))]; // rows are time-ordered, so hours are too (across midnight)
  const chart = hours.map((h) => ({ hour: h, frames: new Set(rows.filter((r) => hourOf(r.ts) === h).map((r) => r.frame_id)).size }));
  const marks = new Map((alerts.data ?? []).filter((a) => hours.includes(hourOf(a.first_ts))).map((a) => [hourOf(a.first_ts), a.severity]));
  const set = (k: keyof typeof empty) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const input = "rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-fg";

  return (
    <div className="flex flex-col gap-3">
      <form onSubmit={(e) => { e.preventDefault(); setApplied(form); }}
        className="grid grid-cols-2 gap-2 rounded-lg border border-line bg-raised p-3 md:grid-cols-4 xl:grid-cols-7">
        <select aria-label="Object" className={input} value={form.object} onChange={set("object")}>
          {OBJECTS.map((o) => <option key={o} value={o}>{o ? pretty(o) : "Any object"}</option>)}
        </select>
        <select aria-label="Color" className={input} value={form.color} onChange={set("color")}>
          {["", ...distinct("color")].map((c) => <option key={c} value={c}>{c ? pretty(c) : "Any color"}</option>)}
        </select>
        <select aria-label="Zone" className={input} value={form.zone} onChange={set("zone")}>
          {["", ...distinct("zone")].map((z) => <option key={z} value={z}>{z ? pretty(z) : "Any zone"}</option>)}
        </select>
        <input aria-label="From (property time)" className={input} type="datetime-local" value={form.from} onChange={set("from")} />
        <input aria-label="To (property time)" className={input} type="datetime-local" value={form.to} onChange={set("to")} />
        <input aria-label="Text search" className={input} placeholder="Text search…" value={form.q} onChange={set("q")} />
        <div className="col-span-2 flex gap-2 md:col-span-1">
          <button className="inline-flex flex-1 items-center justify-center gap-2 lift rounded-md bg-primary px-3 py-1.5 hover:bg-primary-hover text-sm font-semibold text-on-primary"><Search {...ICON_BTN} aria-hidden />Filter</button>
          <button type="button" onClick={() => { setForm(empty); setApplied(empty); clearFocus(); }}
            className="rounded-md border border-line px-3 py-1.5 text-sm text-fg">Reset</button>
        </div>
      </form>

      {focus && (
        <div className="flex items-center gap-2 text-sm text-fg">
          Showing frames for <Badge>{focus.label}</Badge>
          <button onClick={clearFocus} className="inline-flex items-center gap-1 text-xs text-primary-text hover:underline"><X {...ICON} aria-hidden />Show all</button>
        </div>
      )}

      <Card title="Activity by hour" right={<span className="text-[11px] text-muted">Dashed line: hour with a new alert (colored by severity)</span>}>
        <div className="h-48 p-2">
          {frames.loading ? <Skeleton /> : chart.length ? (
            <ResponsiveContainer>
              <BarChart data={chart}>
                <CartesianGrid stroke={tok("line")} vertical={false} />
                <XAxis dataKey="hour" stroke={tok("muted")} fontSize={11} />
                <YAxis allowDecimals={false} stroke={tok("muted")} fontSize={11} width={28} />
                <Tooltip contentStyle={{ background: tok("raised"), border: `1px solid ${tok("line")}`, color: tok("fg") }} cursor={{ fill: tok("surface") }} />
                {[...marks].map(([h, s]) => <ReferenceLine key={h} x={h} stroke={tok(s.toLowerCase())} strokeDasharray="3 3" />)}
                <Bar dataKey="frames" fill={tok("muted")} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <Empty icon={Search} title="No frames to chart" hint="Widen the filters or press Reset." />}
        </div>
      </Card>

      <Card title={`Frames (${new Set(rows.map((r) => r.frame_id)).size})`}>
        <div className="overflow-x-auto">
          {frames.loading ? <Skeleton rows={5} /> : frames.error ? <ErrorNote error={frames.error} />
            : !rows.length ? <Empty icon={Search} title="No frames match these filters" hint="Try fewer filters or press Reset." /> : (
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>{["Time", "Frame", "Zone", "Object", "Entity"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={`${r.frame_id}-${i}`} className="border-t border-line hover:bg-surface">
                    <td className="px-3 py-1.5 font-mono text-muted">{hhmm(r.ts)}</td>
                    <td className="px-3 py-1.5 font-mono text-fg">{r.frame_id}</td>
                    <td className="px-3 py-1.5 text-fg"><Zone zone={r.zone} /></td>
                    <td className="px-3 py-1.5 text-fg">{pretty([r.color, r.make, r.model, r.subtype ?? r.type].filter(Boolean).join(" "))}
                      {r.action !== "unknown" && <span className="text-muted"> · {r.action}</span>}</td>
                    <td className="px-3 py-1.5 text-muted">{pretty(r.entity_id)}</td>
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
