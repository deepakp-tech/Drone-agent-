import { useState } from "react";
import { post } from "./api";
import type { Diff, DiffAlert, EvalResults, FrameRow, InjectResult } from "./types";
import { Badge, Card, Status, sevTone, useLoad } from "./App";
import { AlertCard } from "./Live";

export default function Proof() {
  return (
    <div className="flex flex-col gap-4">
      <DiffPanel />
      <InjectPanel />
      <EvalPanel />
    </div>
  );
}

function DiffPanel() {
  const diff = useLoad<Diff>("/diff");
  const d = diff.data;
  return (
    <Card title="LLM on vs off: alert outcomes">
      <Status loading={diff.loading} error={diff.error} />
      {d && (
        <div className="flex flex-col gap-4 p-4">
          <div className={`flex items-center gap-3 rounded-lg border p-4 ${d.identical ? "border-emerald-600 bg-emerald-950/40" : "border-red-600 bg-red-950/40"}`}>
            <span className={`text-4xl ${d.identical ? "text-emerald-400" : "text-red-400"}`}>{d.identical ? "✓" : "✗"}</span>
            <div>
              <p className="text-lg font-bold">{d.identical ? "Identical" : "Different"}</p>
              <p className="text-sm text-slate-400">Rule, entity, zone, visit, severity, status and unverified flag of every alert, LLM run vs rules-only run. Rules decide; the LLM only explains.</p>
            </div>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <DiffList title="LLM run" rows={d.llm} />
            <DiffList title="Rules-only run" rows={d.fallback} />
          </div>
        </div>
      )}
    </Card>
  );
}

function DiffList({ title, rows }: { title: string; rows: DiffAlert[] }) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold text-slate-400 uppercase">{title} ({rows.length})</h3>
      <Status empty={!rows.length} emptyText="No alerts." />
      <ul className="flex flex-col gap-1 font-mono text-xs">
        {rows.map((r, i) => (
          <li key={i} className="flex flex-wrap items-center gap-1.5 rounded border border-slate-800 px-2 py-1.5">
            <Badge tone={sevTone(r.severity)}>{r.severity}</Badge>{r.rule_id}
            <span className="text-slate-500">{r.entity_id ?? "drone"} · {r.zone ?? "—"}{r.visit_no != null && ` · v${r.visit_no}`}</span>
            {r.status === "resolved" && <Badge tone="green">resolved</Badge>}
            {!!r.unverified && <Badge tone="amber">unverified</Badge>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function InjectPanel() {
  const zones = [...new Set((useLoad<FrameRow[]>("/frames?mode=fallback").data ?? []).map((r) => r.zone).filter(Boolean))] as string[];
  const [desc, setDesc] = useState("Unknown dark van at warehouse back door");
  const [zone, setZone] = useState("");
  const [res, setRes] = useState<{ data?: InjectResult; error?: string; loading?: boolean }>({});

  async function run() {
    setRes({ loading: true });
    try { setRes({ data: await post<InjectResult>("/inject", { description: desc, zone: zone || null }) }); }
    catch (e) { setRes({ error: (e as Error).message }); }
  }

  const r = res.data;
  return (
    <Card title="Inject a frame (sandbox, night time, persists nothing)">
      <div className="flex flex-col gap-3 p-4">
        <textarea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={500} rows={2}
          className="rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm" placeholder="Describe what the drone sees…" />
        <div className="flex flex-wrap gap-2">
          <select value={zone} onChange={(e) => setZone(e.target.value)} className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm">
            <option value="">zone from text</option>
            {zones.map((z) => <option key={z}>{z}</option>)}
          </select>
          <button onClick={run} disabled={res.loading || !desc.trim()}
            className="rounded-md bg-cyan-600 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50">{res.loading ? "Running…" : "Run frame"}</button>
        </div>
        <Status loading={res.loading} error={res.error} />
        {r && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="flex flex-col gap-3">
              <div>
                <h3 className="mb-1 text-xs font-semibold text-slate-400 uppercase">Lines</h3>
                <pre className="overflow-x-auto rounded bg-slate-950 p-2 text-xs whitespace-pre-wrap text-slate-300">{r.lines.join("\n") || "(none)"}</pre>
              </div>
              <div>
                <h3 className="mb-1 text-xs font-semibold text-slate-400 uppercase">Detections ({r.detections.length})</h3>
                <Status empty={!r.detections.length} emptyText="Nothing detected." />
                {r.detections.map((d, i) => (
                  <div key={i} className="flex flex-wrap items-center gap-1.5 text-sm">
                    {[d.color, d.make, d.model, d.subtype ?? d.type].filter(Boolean).join(" ")} · {d.action} · {d.zone}
                    <Badge tone={d.confidence < 0.5 ? "amber" : "slate"}>conf {d.confidence.toFixed(2)}</Badge>
                    <Badge tone={d.source === "llm" ? "violet" : "slate"}>{d.llm_model ?? d.source}</Badge>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <h3 className="mb-1 text-xs font-semibold text-slate-400 uppercase">Alerts ({r.alerts.length})</h3>
              <Status empty={!r.alerts.length} emptyText="No rule fired." />
              <div className="flex flex-col gap-2">{r.alerts.map((a) => <AlertCard key={a.id} a={a} />)}</div>
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}

function EvalPanel() {
  const ev = useLoad<EvalResults>("/eval");
  return (
    <Card title="Eval results">
      <Status loading={ev.loading} />
      {ev.error && <p className="p-4 text-sm text-slate-500">Eval not run yet ({ev.error}).</p>}
      {ev.data && (
        <table className="w-full text-left text-sm">
          <tbody>
            {Object.entries(ev.data).map(([k, v]) => (
              <tr key={k} className="border-t border-slate-800 align-top">
                <td className="px-4 py-2 font-mono text-xs text-slate-400">{k}</td>
                <td className="px-4 py-2">{typeof v === "object" && v !== null
                  ? <pre className="overflow-x-auto text-xs text-slate-300">{JSON.stringify(v, null, 2)}</pre> : String(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
