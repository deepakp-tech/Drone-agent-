// One alert in the rail: what to do, why, which rule, its timeline, coverage and evidence frames.
import { useEffect, useState, type ReactNode } from "react";
import { ArrowLeft, Bell, Check, CheckCircle2, ChevronDown, Circle, Eye, EyeOff, FileText, RefreshCw, Sparkles, TrendingUp } from "lucide-react";
import { get } from "./api";
import type { Alert, AlertContext, Feed, FrameDetail, Mode } from "./types";
import { clipThumb } from "./VideoPanel";
import type { OpenFrames } from "./App";
import type { AlertEv } from "./player";
import {
  Badge, CopyButton, ErrorNote, GuardedBadge, ICON, ICON_BTN, ResolvedBadge, RuleBadge, SEV, SevBadge, Skeleton, SourceBadge,
  UnverifiedBadge, Zone, hhmm, pretty, prettyText,
} from "./ui";

const EVIDENCE_MAX = 6; // newest frames shown; the Explorer link has them all
const SITE = "demo-property";
const LADDER = { HIGH: ["Verify on camera", "Notify guard", "Call police"], MEDIUM: ["Verify on camera", "Notify guard"], LOW: ["Log & monitor"] };
type Local = "open" | "ack" | "closed";
const local = new Map<string, Local>(); // operator clicks, this page load only; the API is read-only

type Props = { a: Alert; history: AlertEv[]; ctx?: AlertContext; mode: Mode; feed: Feed; seek: (t: number) => void; back: () => void; openFrames: OpenFrames; link: string };

export default function AlertDetail({ a, history, ctx, mode, feed, seek, back, openFrames, link }: Props) {
  const resolved = a.status === "resolved";
  return (
    <article data-alert-detail className="flex flex-col gap-4">
      <div className="flex items-start gap-2">
        <button onClick={back} aria-label="Back to alerts" className="rounded p-1 text-muted hover:text-fg"><ArrowLeft {...ICON_BTN} aria-hidden /></button>
        <div className="flex flex-1 flex-col gap-1.5">
          <h2 className="text-base font-semibold text-fg">{a.message}</h2>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <SevBadge s={a.severity} />
            {resolved ? <ResolvedBadge /> : <Badge>{pretty(a.status)}</Badge>}
            {!!a.unverified && <UnverifiedBadge />}
            <Zone zone={a.zone} />{a.entity_id && <span>· {pretty(a.entity_id)}</span>}
            <span className="ml-auto"><CopyButton text={link} label="Copy link" /></span>
          </div>
        </div>
      </div>

      <Section title={resolved ? "Was suggested" : "Do now"}>
        <dl className={`grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 rounded-md border px-3 py-2 text-sm ${resolved ? "border-line bg-surface" : SEV[a.severity].card}`}>
          <dt className="text-muted">Drone</dt><dd className="font-semibold text-fg">{ctx?.drone_action ?? "—"}</dd>
          <dt className="text-muted">Operator</dt>
          <dd className="font-semibold text-fg">{a.suggested_action ? prettyText(a.suggested_action) : "—"}{!!a.action_guarded && <span className="ml-2 align-middle"><GuardedBadge /></span>}</dd>
        </dl>
      </Section>

      <Section title="Verification">
        <p className="flex flex-wrap gap-x-2 text-sm text-fg">
          <span>Rule fired <Check {...ICON} className="inline text-ok" aria-label="yes" /></span><span className="text-muted">·</span>
          <span>AI explained {a.enrichment_source === "llm" ? <Check {...ICON} className="inline text-ok" aria-label="yes" />
            : <span className="text-muted">{a.enrichment_source === "fallback" ? "fallback" : "—"}</span>}</span><span className="text-muted">·</span>
          <span>{!a.entity_id ? "Drone telemetry" : a.unverified ? <span className="text-medium">Detection unverified</span> : "Detection verified"}</span>
        </p>
      </Section>

      <Ladder a={a} />

      <Section title="Why" right={a.enrichment_source && <SourceBadge source={a.enrichment_source} model={a.enrichment_model} />}>
        <p className="text-sm text-fg">{a.explanation ? prettyText(a.explanation) : <span className="text-muted">No AI explanation in this mode; the rule below is the reason.</span>}</p>
      </Section>

      <Section title="Rule">
        <div className="flex flex-col items-start gap-1 text-sm text-fg">
          <RuleBadge rule={a.rule_id} />
          <p className="font-mono text-xs">{ctx?.rule_detail ?? "—"}</p>
        </div>
      </Section>

      <Section title="Coverage">
        <p className="flex items-center gap-2 text-sm text-fg">
          {ctx?.zone_unobserved_min == null ? <><Eye {...ICON} className="text-muted" aria-hidden />Drone alert: not tied to a watched zone.</>
            : ctx.zone_unobserved_min === 0 ? <><Eye {...ICON} className="text-ok" aria-hidden />Drone is over {pretty(a.zone)} now.</>
            : ctx.zone_unobserved_min > 15 ? <><EyeOff {...ICON} className="text-medium" aria-hidden />{pretty(a.zone)} unwatched {ctx.zone_unobserved_min} min before this.</>
            : <><Eye {...ICON} className="text-ok" aria-hidden />{pretty(a.zone)} patrolled {ctx.zone_unobserved_min} min before this.</>}
        </p>
      </Section>

      <Section title={`Timeline (${history.length})`}>
        <ol className="flex flex-col gap-1.5 border-l border-line pl-3 text-sm">
          {history.map((e, i) => <TimelineRow key={i} e={e} />)}
        </ol>
      </Section>

      <Section title={`Evidence (${a.frame_ids.length} frame${a.frame_ids.length === 1 ? "" : "s"})`}
        right={a.frame_ids.length > 0 && <button onClick={() => openFrames(a.frame_ids, `${pretty(a.rule_id)} (${a.id})`)} className="text-xs text-primary-text hover:underline">Open in Explorer</button>}>
        {a.frame_ids.length ? <Evidence ids={a.frame_ids.slice(-EVIDENCE_MAX)} mode={mode} feed={feed} seek={seek} openFrames={openFrames} />
          : <p className="text-sm text-muted">Telemetry alert: no video frames.</p>}
      </Section>

      <Section title="Alarm JSON" right={<CopyButton text={alarm(a)} label="Copy" />}>
        <pre className="overflow-x-auto rounded bg-bg p-2 font-mono text-[11px] text-fg">{alarm(a)}</pre>
      </Section>

      <details className="group">
        <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-semibold text-muted">
          <ChevronDown {...ICON} className="transition group-open:rotate-180" aria-hidden />Raw JSON
        </summary>
        <pre className="mt-2 overflow-x-auto rounded bg-bg p-2 font-mono text-[11px] text-fg">{JSON.stringify({ ...a, context: ctx }, null, 2)}</pre>
      </details>
    </article>
  );
}

/** Hand-off payload for an alarm-receiving centre; fields only, no free text. */
function alarm(a: Alert): string {
  return JSON.stringify({
    event: a.entity_id ? "security_alarm" : "drone_safety", severity: a.severity, site: SITE, zone: a.zone,
    entity: a.entity_id, rule: a.rule_id, evidence_frame_ids: a.frame_ids, ts: a.first_ts,
  }, null, 2);
}

function Ladder({ a }: { a: Alert }) {
  const [st, setSt] = useState<Local>(a.status === "resolved" ? "closed" : local.get(a.id) ?? "open");
  const set = (v: Local) => { local.set(a.id, v); setSt(v); };
  const done = (i: number) => st === "closed" || (st === "ack" && i === 0);
  return (
    <Section title="Response ladder" right={<span className="text-[11px] text-muted">this session only, not saved</span>}>
      <ol className="flex flex-col gap-1 text-sm">
        {LADDER[a.severity].map((step, i) => (
          <li key={step} className={`flex items-center gap-2 ${done(i) ? "text-muted line-through" : "text-fg"}`}>
            {done(i) ? <CheckCircle2 {...ICON} className="text-ok" aria-label="done" /> : <Circle {...ICON} className="text-muted" aria-label="to do" />}
            {i + 1}. {step}
          </li>
        ))}
      </ol>
      {st !== "closed" && (
        <div className="flex gap-2">
          {st === "open" && <button onClick={() => set("ack")} className="rounded-md border border-line px-3 py-1 text-xs text-fg hover:bg-surface">Acknowledge</button>}
          <button onClick={() => set("closed")} className="rounded-md border border-line px-3 py-1 text-xs text-fg hover:bg-surface">Resolve</button>
        </div>
      )}
      {st === "closed" && <p className="text-xs text-ok">Closed{a.status === "resolved" ? " (condition cleared)" : " by operator"}.</p>}
    </Section>
  );
}

function Section({ title, right, children }: { title: string; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2"><h3 className="text-[11px] font-semibold tracking-wide text-muted uppercase">{title}</h3>{right}</div>
      {children}
    </section>
  );
}

function TimelineRow({ e }: { e: AlertEv }) {
  const [Icon, label, tone] =
    e.kind === "alert" ? [Bell, `Raised ${SEV[e.payload.severity].label.toLowerCase()}`, SEV[e.payload.severity].text]
    : e.kind === "resolved" ? [CheckCircle2, "Resolved", "text-ok"]
    : e.kind === "enriched" ? (e.payload.enrichment_source === "llm"
      ? [Sparkles, `Explained by AI (${e.payload.enrichment_model ?? "LLM"})`, "text-ai"]
      : [FileText, "Template explanation (fallback)", "text-muted"])
    : e.escalated ? [TrendingUp, `Escalated to ${SEV[e.payload.severity].label.toLowerCase()}`, SEV[e.payload.severity].text]
    : [RefreshCw, "Re-notified", "text-muted"];
  return (
    <li className="flex flex-col">
      <span className="flex items-center gap-2">
        <span className="font-mono text-xs text-muted">{hhmm(e.ts)}</span>
        <Icon {...ICON} className={tone} aria-hidden /><span className="text-fg">{label}</span>
      </span>
      {e.context && e.kind !== "enriched" && <span className="pl-12 font-mono text-[11px] text-muted">{e.context.rule_detail}</span>}
    </li>
  );
}

function Evidence({ ids, mode, feed, seek, openFrames }: { ids: string[]; mode: Mode; feed: Feed; seek: (t: number) => void; openFrames: OpenFrames }) {
  const [state, setState] = useState<{ frames?: FrameDetail[]; error?: string }>({});
  const key = ids.join(",");
  useEffect(() => {
    let live = true;
    setState({});
    Promise.all(key.split(",").map((id) => get<FrameDetail>(`/frames/${encodeURIComponent(id)}?mode=${mode}&feed=${feed}`)))
      .then((frames) => live && setState({ frames }), (e: Error) => live && setState({ error: e.message }));
    return () => { live = false; };
  }, [key, mode, feed]);
  if (state.error) return <ErrorNote error={state.error} />;
  if (!state.frames) return <Skeleton rows={2} />;
  return (
    <ul className="flex flex-col gap-1.5">
      {state.frames.map((f) => (
        <li key={f.frame_id}>
          <button onClick={() => feed === "clip" ? seek(new Date(f.ts).getTime()) : openFrames([f.frame_id], f.frame_id)}
            title={feed === "clip" ? "Seek the video to this frame" : "Open in Explorer"}
            className="flex w-full flex-col gap-0.5 rounded-md border border-line px-3 py-2 text-left hover:bg-surface">
            {feed === "clip" && <img src={clipThumb(f.frame_id)} alt={`Frame ${f.frame_id}`} loading="lazy" className="mb-1 aspect-video w-full rounded object-cover" />}
            <span className="flex items-center gap-2 text-xs text-muted"><span className="font-mono">{hhmm(f.ts)}</span><span className="font-mono">{f.frame_id}</span><Zone zone={f.zone} />{!!f.telemetry_stale && <Badge tone="medium">Telemetry stale</Badge>}</span>
            <span className="text-sm text-fg">“{f.description}”</span>
            <span className="text-xs text-muted">{f.detections.map((d) => `${pretty([d.color, d.make, d.model, d.subtype ?? d.type].filter(Boolean).join(" "))} (${d.confidence.toFixed(2)})`).join(", ") || "No detections"}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
