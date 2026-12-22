import { useState } from "react";
import { CheckCircle2, FlaskConical, Play, ShieldCheck, XCircle } from "lucide-react";
import { post } from "./api";
import type { Diff, DiffAlert, EvalResults, FrameRow, InjectResult } from "./types";
import { Card, Empty, ErrorNote, ICON_BTN, ResolvedBadge, SevBadge, Skeleton, SourceBadge, UnverifiedBadge, Badge, pretty, useLoad } from "./ui";
import { AlertCard } from "./Live";

export default function Proof() {
  return (
    <div className="flex flex-col gap-3">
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
      {diff.loading && <Skeleton rows={4} />}
      {diff.error && <ErrorNote error={diff.error} />}
      {d && (
        <div className="flex flex-col gap-4 p-4">
          <div className={`flex items-center gap-3 rounded-md border p-4 ${d.identical ? "border-ok/40 bg-ok/12" : "border-high/40 bg-high/12"}`}>
            {d.identical ? <CheckCircle2 size={32} strokeWidth={1.75} className="text-ok" aria-hidden /> : <XCircle size={32} strokeWidth={1.75} className="text-high" aria-hidden />}
            <div>
              <p className="text-lg font-semibold text-fg">{d.identical ? "Identical" : "Different"}</p>
              <p className="text-sm text-muted">Rule, entity, zone, visit, severity, status and unverified flag of every alert, LLM run vs rules-only run. Rules decide; the LLM only explains.</p>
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
      <h3 className="mb-2 text-xs font-semibold text-muted">{title} ({rows.length})</h3>
      {!rows.length && <Empty icon={ShieldCheck} title="No alerts" />}
      <ul className="flex flex-col gap-1 text-sm">
        {rows.map((r, i) => (
          <li key={i} className="flex flex-wrap items-center gap-1.5 rounded border border-line px-2 py-1.5">
            <SevBadge s={r.severity} /><span className="text-fg">{pretty(r.rule_id)}</span>
            <span className="text-muted">{r.entity_id ? pretty(r.entity_id) : "Drone"} · {pretty(r.zone)}{r.visit_no != null && ` · visit ${r.visit_no}`}</span>
            {r.status === "resolved" && <ResolvedBadge />}
            {!!r.unverified && <UnverifiedBadge />}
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
    <Card title="Inject a frame (sandbox at 02:30, persists nothing)">
      <div className="flex flex-col gap-3 p-4">
        <textarea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={500} rows={2} aria-label="Frame description"
          className="rounded-md border border-line bg-bg p-2 text-sm text-fg" placeholder="Describe what the drone sees…" />
        <div className="flex flex-wrap gap-2">
          <select value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Zone" className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-fg">
            <option value="">Zone from text</option>
            {zones.map((z) => <option key={z} value={z}>{pretty(z)}</option>)}
          </select>
          <button onClick={run} disabled={res.loading || !desc.trim()}
            className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-1.5 text-sm font-semibold text-on-primary disabled:opacity-50"><Play {...ICON_BTN} aria-hidden />{res.loading ? "Running…" : "Run frame"}</button>
        </div>
        {res.loading && <Skeleton rows={3} />}
        {res.error && <ErrorNote error={res.error} />}
        {!r && !res.loading && !res.error && <Empty icon={Play} title="No frame run yet" hint="Edit the description and press Run frame." />}
        {r && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="flex flex-col gap-3">
              <div>
                <h3 className="mb-1 text-xs font-semibold text-muted">Lines</h3>
                <pre className="overflow-x-auto rounded bg-bg p-2 font-mono text-xs whitespace-pre-wrap text-fg">{r.lines.join("\n") || "(none)"}</pre>
              </div>
              <div>
                <h3 className="mb-1 text-xs font-semibold text-muted">Detections ({r.detections.length})</h3>
                {!r.detections.length && <p className="text-sm text-muted">Nothing detected. Try naming a person or vehicle.</p>}
                {r.detections.map((d, i) => (
                  <div key={i} className="flex flex-wrap items-center gap-1.5 text-sm text-fg">
                    {pretty([d.color, d.make, d.model, d.subtype ?? d.type].filter(Boolean).join(" "))} · {d.action} · {pretty(d.zone)}
                    <Badge tone={d.confidence < 0.5 ? "medium" : "neutral"}>Confidence {d.confidence.toFixed(2)}</Badge>
                    <SourceBadge source={d.source} model={d.llm_model} />
                  </div>
                ))}
              </div>
            </div>
            <div>
              <h3 className="mb-1 text-xs font-semibold text-muted">Alerts ({r.alerts.length})</h3>
              {!r.alerts.length && <p className="text-sm text-muted">No rule fired for this frame.</p>}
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
      {ev.loading && <Skeleton rows={3} />}
      {ev.error && <ErrorNote error={ev.error} />}
      {ev.data && !Object.keys(ev.data).length && <Empty icon={FlaskConical} title="Eval not run yet" hint={<>Run <code className="font-mono">make eval</code>, then reload this tab.</>} />}
      {ev.data && !!Object.keys(ev.data).length && (
        <table className="w-full text-left text-sm">
          <tbody>
            {Object.entries(ev.data).map(([k, v]) => (
              <tr key={k} className="border-t border-line align-top">
                <td className="px-4 py-2 text-muted">{pretty(k)}</td>
                <td className="px-4 py-2 text-fg">{typeof v === "object" && v !== null
                  ? <pre className="overflow-x-auto font-mono text-xs">{JSON.stringify(v, null, 2)}</pre> : String(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
