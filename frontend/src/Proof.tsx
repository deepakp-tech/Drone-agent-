import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CheckCircle2, FlaskConical, MinusCircle, ShieldCheck, XCircle } from "lucide-react";
import type { Diff, DiffAlert, EvalResults } from "./types";
import { Badge, Card, Empty, ErrorNote, ResolvedBadge, SevBadge, Skeleton, SourceBadge, UnverifiedBadge, pretty, tok, useLoad, useTheme } from "./ui";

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

const pct = (v: number) => `${Math.round(v * 100)}%`;

function EvalPanel() {
  const ev = useLoad<EvalResults | Record<string, never>>("/eval");
  const r = ev.data && "perception" in ev.data ? (ev.data as EvalResults) : null;
  return (
    <Card title="Scorecard: eval results">
      {ev.loading && <Skeleton rows={3} />}
      {ev.error && <ErrorNote error={ev.error} />}
      {ev.data && !r && <Empty icon={FlaskConical} title="Eval not run yet" hint={<>Run <code className="font-mono">make eval</code>, then reload this tab.</>} />}
      {r && <Scorecard r={r} />}
    </Card>
  );
}

function Scorecard({ r }: { r: EvalResults }) {
  useTheme(); // re-render on theme change so tok() re-reads the chart colors
  const { perception: p, alerts: a, qa, llm, latency_ms: lat } = r;
  const declined = (m: "llm" | "fallback" | "hybrid") => qa.items.filter((i) => !i[`${m}_ok`] && i[`${m}_answer`] === CANT).length;
  const fields = p.fields.map((f) => ({ name: pretty(f), llm: p.llm[f], regex: p.fallback[f] }));
  const outcomes = [
    { name: "Alert precision", llm: a.llm.precision, regex: a.fallback.precision },
    { name: "Alert recall", llm: a.llm.recall, regex: a.fallback.recall },
    { name: "Q&A accuracy", llm: qa.llm, regex: qa.fallback, hybrid: qa.hybrid },
  ];
  return (
    <div className="flex flex-col gap-5 p-4">
      <p className="text-sm text-muted">
        {r.frames} noisy frames ({r.labelled_detections} hand-labelled detections: typos, synonyms, vague wording, two people in one frame, unknown makes) and {qa.questions} questions on the demo day.
        {" "}{llm.llm_detection_share >= 1 ? "Every LLM-run detection came from the LLM (none fell back to regex)."
          : `${pct(llm.llm_detection_share)} of LLM-run detections came from the LLM and ${pct(1 - llm.llm_detection_share)} fell back to regex.`}
      </p>
      <div className="grid gap-5 lg:grid-cols-2">
        <section>
          <h3 className="mb-2 text-xs font-semibold text-muted">Perception accuracy per field</h3>
          <Bars data={fields} />
          <MiniTable head={["Field", "LLM", "Regex"]} rows={fields.map((f) => [f.name, pct(f.llm), pct(f.regex)])} />
        </section>
        <section>
          <h3 className="mb-2 text-xs font-semibold text-muted">Alerts vs labels ({a.expected} expected) and Q&A</h3>
          <Bars data={outcomes} />
          <MiniTable head={["Run", "Precision", "Recall", "TP", "FP", "FN"]} rows={([["LLM", a.llm], ["Regex", a.fallback], ["Oracle (perfect perception)", a.oracle]] as const)
            .map(([n, s]) => [n, pct(s.precision), pct(s.recall), s.tp, s.fp, s.fn])} />
        </section>
      </div>
      <section>
        <h3 className="mb-2 text-xs font-semibold text-muted">Questions: router {pct(qa.fallback)} · agent {pct(qa.llm)} · hybrid {pct(qa.hybrid)}; wrong: {qa.wrong.fallback} · {qa.wrong.llm} · {qa.wrong.hybrid}; declined: {declined("fallback")} · {declined("llm")} · {declined("hybrid")}</h3>
        <MiniTable head={["Question", "Router", "Agent", "Hybrid (/ask)"]} rows={qa.items.map((i) => [
          i.question + (i.suggested ? "" : " *"),
          <Ok key="f" ok={i.fallback_ok} answer={i.fallback_answer} />,
          <span key="a" className="inline-flex items-center gap-1.5"><Ok ok={i.llm_ok} answer={i.llm_answer} /><SourceBadge source={i.llm_source} model={i.llm_model} />{i.quota_limited && <Badge tone="medium" title="Agent answer never produced: provider quota / model failures">Quota-limited</Badge>}</span>,
          <span key="h" className="inline-flex items-center gap-1.5"><Ok ok={i.hybrid_ok} answer={i.hybrid_answer} /><SourceBadge source={i.hybrid_source} /></span>,
        ])} />
        <p className="mt-1 text-xs text-muted">* not one of the suggested questions</p>
      </section>
      <p className="text-sm text-muted">
        p50 perception {lat.perception_llm_p50} ms LLM · {lat.perception_fallback_p50} ms regex; Q&A {lat.qa_llm_p50} ms agent · {lat.qa_fallback_p50} ms router.
        {" "}Live LLM calls {llm.live_calls} of {llm.budget} ({llm.calls_per_frame}/frame); models: {Object.entries(llm.models).map(([m, n]) => `${m} ×${n}`).join(", ") || "cache / none"}.
      </p>
    </div>
  );
}

function Bars({ data }: { data: { name: string; llm: number; regex: number; hybrid?: number }[] }) {
  return (
    <div className="h-56">
      <ResponsiveContainer>
        <BarChart data={data} barGap={2} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={tok("line")} vertical={false} />
          <XAxis dataKey="name" stroke={tok("muted")} fontSize={11} interval={0} />
          <YAxis domain={[0, 1]} tickFormatter={pct} stroke={tok("muted")} fontSize={11} width={40} />
          <Tooltip formatter={(v) => pct(Number(v))} contentStyle={{ background: tok("raised"), border: `1px solid ${tok("line")}`, color: tok("fg") }} cursor={{ fill: tok("surface") }} />
          <Legend itemSorter={(i) => ["llm", "regex", "hybrid"].indexOf(String(i.dataKey))} formatter={(v) => <span style={{ color: tok("fg") }}>{v}</span>} wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="llm" name="LLM" fill={tok("series-1")} radius={[4, 4, 0, 0]} maxBarSize={22} />
          <Bar dataKey="regex" name="Regex / router" fill={tok("series-2")} radius={[4, 4, 0, 0]} maxBarSize={22} />
          {data.some((d) => d.hybrid != null) && <Bar dataKey="hybrid" name="Hybrid (/ask)" fill={tok("series-3")} radius={[4, 4, 0, 0]} maxBarSize={22} />}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function MiniTable({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <table className="mt-2 w-full text-left text-sm">
      <thead className="text-xs text-muted"><tr>{head.map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}</tr></thead>
      <tbody>{rows.map((row, i) => <tr key={i} className="border-t border-line">{row.map((c, j) => <td key={j} className="px-2 py-1 text-fg">{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

const CANT = "I can't answer that from the data."; // agent.CANT: a decline, not a wrong answer (same split as eval.py "wrong")
const Ok = ({ ok, answer }: { ok: boolean; answer: string }) => ok
  ? <CheckCircle2 size={14} strokeWidth={1.75} className="text-ok" aria-label="correct" />
  : answer === CANT ? <span className="inline-flex items-center gap-1 text-xs text-muted"><MinusCircle size={14} strokeWidth={1.75} aria-hidden />declined</span>
  : <span className="inline-flex items-center gap-1 text-xs text-fg"><XCircle size={14} strokeWidth={1.75} className="text-high" aria-hidden />wrong</span>;
