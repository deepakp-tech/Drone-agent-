import { CheckCircle2, FlaskConical, ShieldCheck, XCircle } from "lucide-react";
import type { Diff, DiffAlert, EvalResults } from "./types";
import { Card, Empty, ErrorNote, ResolvedBadge, SevBadge, Skeleton, UnverifiedBadge, pretty, useLoad } from "./ui";

export default function Proof() {
  return (
    <div className="flex flex-col gap-3">
      <DiffPanel />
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

function EvalPanel() {
  const ev = useLoad<EvalResults>("/eval");
  return (
    <Card title="Scorecard: eval results">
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
