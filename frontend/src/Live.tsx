import { useEffect, useRef, useState } from "react";
import {
  BatteryWarning, BellRing, Car, CheckCircle2, ChevronDown, ChevronsRight, Gauge, Mountain, Pause, Play, RefreshCw,
  RotateCcw, Scale, ShieldCheck, SkipForward, Truck, TrendingUp, User, WifiOff, type LucideIcon,
} from "lucide-react";
import type { Alert } from "./types";
import type { OpenFrames } from "./App";
import { KEY_MOMENTS, type LogEntry, type Player } from "./player";
import {
  Badge, Card, Chip, Empty, ErrorNote, GuardedBadge, ICON, ICON_BTN, RANK, ResolvedBadge, RuleBadge, SEV, Skeleton,
  SourceBadge, UnverifiedBadge, Zone, hhmm, pretty,
} from "./ui";

const DRONE_RULES = new Set(["telemetry_gap", "low_battery", "altitude_out_of_band"]);
const RULE_ICON: Record<string, LucideIcon> = { telemetry_gap: WifiOff, low_battery: BatteryWarning, altitude_out_of_band: Mountain };
const FILTERS = ["All", "Alerts", "People", "Vehicles", "Drone"] as const;
type Filter = (typeof FILTERS)[number];
const ms = (iso: string) => new Date(iso).getTime();

export default function Live({ player: p, openFrames }: { player: Player; openFrames: OpenFrames }) {
  if (p.loading) return <Card title="Replay"><Skeleton rows={6} /></Card>;
  if (p.error) return <Card title="Replay"><ErrorNote error={p.error} /></Card>;
  const all = p.order.map((id) => p.alerts[id]);
  const open = all.filter((a) => a.status !== "resolved")
    .sort((a, b) => RANK[b.severity] - RANK[a.severity] || b.first_ts.localeCompare(a.first_ts));
  const resolved = all.filter((a) => a.status === "resolved");
  const card = (a: Alert) => <AlertCard key={`${a.id}-${p.escalatedAt[a.id] ?? 0}`} a={a} escalated={a.id in p.escalatedAt} openFrames={openFrames} />;
  return (
    <div className="flex flex-col gap-3 md:h-full">
      <Controls p={p} />
      <div className="grid gap-3 md:min-h-0 md:flex-1 md:grid-cols-5">
        <Log p={p} />
        <Card title={`Alerts (${open.length} open)`} className="order-1 md:order-2 md:col-span-3">
          <div className="flex max-h-[70vh] flex-col gap-2 overflow-y-auto p-3 md:max-h-none md:flex-1">
            {!all.length && <Empty icon={ShieldCheck} title="No alerts yet" hint="Alerts appear here as rules fire during the replay." />}
            {open.map(card)}
            {!!resolved.length && (
              <details className="group">
                <summary className="flex cursor-pointer list-none items-center gap-2 py-1 text-xs font-semibold text-muted">
                  <ChevronDown {...ICON} className="transition group-open:rotate-180" aria-hidden />Resolved ({resolved.length})
                </summary>
                <div className="mt-2 flex flex-col gap-2">{resolved.map(card)}</div>
              </details>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

function Controls({ p }: { p: Player }) {
  const start = p.evs.length ? ms(p.evs[0].ts) : 0, end = p.evs.length ? ms(p.evs[p.evs.length - 1].ts) : 1;
  const pos = (iso: string) => `${((ms(iso) - start) / (end - start)) * 100}%`;
  const btn = "inline-flex items-center gap-2 rounded-md border border-line px-3 py-1.5 text-sm text-fg hover:bg-surface-2";
  return (
    <div className="flex shrink-0 flex-col gap-3 rounded-lg border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center gap-2">
        <button onClick={p.toggle} className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-1.5 text-sm font-semibold text-on-primary hover:brightness-110">
          {p.playing ? <><Pause {...ICON_BTN} aria-hidden />Pause</> : <><Play {...ICON_BTN} aria-hidden />{p.done ? "Replay again" : p.idx ? "Resume" : "Play"}</>}
        </button>
        <button onClick={p.step} disabled={p.done} className={`${btn} disabled:opacity-50`} title="Step to next event"><SkipForward {...ICON_BTN} aria-hidden />Step</button>
        <button onClick={p.restart} className={btn} title="Restart from the beginning"><RotateCcw {...ICON_BTN} aria-hidden />Restart</button>
        <div className="flex items-center gap-1 rounded-md border border-line p-0.5 text-xs" role="group" aria-label="Replay speed">
          <Gauge {...ICON_BTN} className="mx-1 text-muted" aria-label="Speed" />
          {[1, 10, 60].map((s) => (
            <button key={s} onClick={() => p.setSpeed(s)} aria-pressed={p.speed === s}
              className={`rounded px-2.5 py-1 ${p.speed === s ? "bg-primary font-semibold text-on-primary" : "text-muted hover:text-fg"}`}>{s}x</button>
          ))}
        </div>
        <span className="text-xs text-muted" aria-live="polite">{p.done ? "Replay finished." : p.playing ? "Replaying…" : p.idx ? "Paused." : ""}</span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-muted">Key moments:</span>
        {KEY_MOMENTS.map((m) => <Chip key={m} onClick={() => p.jump(m)}><ChevronsRight {...ICON} aria-hidden /><span className="font-mono">{m}</span></Chip>)}
      </div>
      <div className="relative h-7 cursor-pointer rounded bg-surface-2" role="slider" aria-label="Replay timeline" aria-valuenow={p.idx} aria-valuemax={p.evs.length}
        onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); p.seekMs(start + ((e.clientX - r.left) / r.width) * (end - start)); }}>
        {p.evs.flatMap((ev) => ev.kind === "alert" ? [ev] : []).map((ev) => (
          <span key={ev.payload.id} title={`${hhmm(ev.ts)} ${ev.payload.message}`} style={{ left: pos(ev.ts) }}
            className={`absolute top-1 bottom-1 w-1 -translate-x-1/2 rounded-sm ${SEV[ev.payload.severity].stripe}`} />
        ))}
        {p.now && <span className="absolute -top-0.5 -bottom-0.5 w-0.5 bg-primary" style={{ left: pos(p.now) }} aria-hidden />}
        <span className="absolute bottom-0 left-1 font-mono text-[11px] text-muted">{p.evs.length ? hhmm(p.evs[0].ts) : ""}</span>
        <span className="absolute right-1 bottom-0 font-mono text-[11px] text-muted">{p.evs.length ? hhmm(p.evs[p.evs.length - 1].ts) : ""}</span>
      </div>
    </div>
  );
}

function Log({ p }: { p: Player }) {
  const [filter, setFilter] = useState<Filter>("All");
  const [openMobile, setOpenMobile] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const rows = p.log.filter((e) => matches(e, filter));
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [rows.length]);
  return (
    <Card className="order-2 md:order-1 md:col-span-2" title={`Log (${rows.length})`}
      right={<button onClick={() => setOpenMobile((o) => !o)} className="text-xs text-primary md:hidden" aria-expanded={openMobile}>{openMobile ? "Hide" : "Show"}</button>}>
      <div className={`${openMobile ? "flex" : "hidden"} min-h-0 flex-1 flex-col md:flex`}>
        <div className="flex flex-wrap gap-1.5 border-b border-line px-3 py-2">
          {FILTERS.map((f) => <Chip key={f} active={filter === f} onClick={() => setFilter(f)}>{f}</Chip>)}
        </div>
        <div ref={box} className="max-h-[60vh] min-h-0 flex-1 overflow-y-auto px-3 py-1 text-sm leading-normal md:max-h-none">
          {!rows.length && <Empty icon={Play} title={p.idx ? "No events match this filter" : "Nothing replayed yet"} hint={p.idx ? "Pick another filter." : "Press Play or jump to a key moment."} />}
          {rows.map((e) => <LogRow key={e.i} e={e} />)}
        </div>
      </div>
    </Card>
  );
}

function matches({ ev }: LogEntry, f: Filter): boolean {
  const who = ev.kind === "log" ? ev.payload.signature ?? "" : ev.payload.entity_id ?? "";
  if (f === "Alerts") return ev.kind !== "log";
  if (f === "People") return who.includes("person");
  if (f === "Vehicles") return who.includes("vehicle");
  if (f === "Drone") return ev.kind !== "log" && DRONE_RULES.has(ev.payload.rule_id);
  return true;
}

function LogRow({ e: { ev, escalated } }: { e: LogEntry }) {
  let Icon: LucideIcon | null, text: string, tone = "text-muted";
  if (ev.kind === "log") {
    const [type, subtype] = (ev.payload.signature ?? "").split(":");
    Icon = type === "person" ? User : type === "vehicle" ? (subtype === "car" ? Car : Truck) : null;
    text = ev.payload.text.replace(/, \d\d:\d\d\.$/, "");
  } else {
    const a = ev.payload;
    tone = ev.kind === "resolved" ? "text-emerald-300" : SEV_TEXT[a.severity];
    Icon = ev.kind === "resolved" ? CheckCircle2 : RULE_ICON[a.rule_id] ?? (ev.kind === "alert" ? BellRing : escalated ? TrendingUp : RefreshCw);
    const label = ev.kind === "alert" ? `New ${SEV[a.severity].label.toLowerCase()} alert` : ev.kind === "resolved" ? "Resolved"
      : escalated ? `Escalated to ${SEV[a.severity].label.toLowerCase()}` : "Re-notified";
    text = `${label}: ${a.message}${a.unverified ? " (unverified)" : ""}`;
  }
  return (
    <div className="flex items-start gap-2 border-b border-line/70 py-1.5">
      <span className="shrink-0 font-mono text-xs leading-5 text-muted">{hhmm(ev.ts)}</span>
      <span className={`mt-0.5 w-3.5 shrink-0 ${tone}`}>{Icon && <Icon {...ICON} aria-hidden />}</span>
      <span className="flex-1 text-fg">{text}</span>
      {ev.kind === "log" ? <SourceBadge source={ev.payload.source} /> : <Badge icon={Scale} title={`Rule: ${ev.payload.rule_id}`}>Rule</Badge>}
    </div>
  );
}
const SEV_TEXT = { HIGH: "text-red-300", MEDIUM: "text-amber-200", LOW: "text-sky-200" } as const;
const DO_NOW = { HIGH: "bg-red-500/15", MEDIUM: "bg-amber-400/15", LOW: "bg-sky-400/15" } as const;

export function AlertCard({ a, escalated, openFrames }: { a: Alert; escalated?: boolean; openFrames?: OpenFrames }) {
  const resolved = a.status === "resolved";
  const Icon = resolved ? CheckCircle2 : SEV[a.severity].icon;
  return (
    <article className={`relative shrink-0 overflow-hidden rounded-md border border-line bg-surface py-3 pr-3 pl-4 ${escalated && !resolved ? "escalate" : ""}`}>
      <span className={`absolute inset-y-0 left-0 w-1 ${resolved ? "bg-slate-600" : SEV[a.severity].stripe}`} aria-hidden />
      <div className="flex items-start gap-2">
        <Icon {...ICON_BTN} className={`mt-0.5 shrink-0 ${resolved ? "text-emerald-300" : SEV_TEXT[a.severity]}`} aria-label={resolved ? "Resolved" : SEV[a.severity].label} />
        <h3 className={`flex-1 font-semibold ${resolved ? "text-muted" : "text-fg"}`}>{a.message}</h3>
        <span className="shrink-0 font-mono text-xs text-muted">{hhmm(a.first_ts)}{a.last_ts !== a.first_ts && `–${hhmm(a.last_ts)}`}</span>
      </div>
      {a.suggested_action && (
        <div className={`mt-2 flex gap-2 rounded px-3 py-2 text-sm ${resolved ? "bg-surface-2" : DO_NOW[a.severity]}`}>
          <span className="shrink-0 font-semibold text-fg">{resolved ? "Was:" : "Do now:"}</span><span className={resolved ? "text-muted" : "text-fg"}>{a.suggested_action}</span>
        </div>
      )}
      {a.explanation && <p className="mt-2 text-sm text-muted">{a.explanation}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
        {escalated && <Badge tone="red" icon={TrendingUp}>Escalated</Badge>}
        {resolved && <ResolvedBadge />}
        <RuleBadge rule={a.rule_id} />
        {!!a.unverified && <UnverifiedBadge />}
        {!!a.action_guarded && <GuardedBadge />}
        {a.enrichment_source && <SourceBadge source={a.enrichment_source} model={a.enrichment_model} />}
        <Zone zone={a.zone} />
        {a.entity_id && <span>· {pretty(a.entity_id)}</span>}
        {a.occurrences > 1 && <span>· seen {a.occurrences}×</span>}
        {openFrames && a.frame_ids.length > 0 && (
          <button onClick={() => openFrames(a.frame_ids, `${pretty(a.rule_id)} (${a.id})`)} className="ml-auto text-primary underline-offset-2 hover:underline">
            View {a.frame_ids.length} frame{a.frame_ids.length > 1 ? "s" : ""}
          </button>
        )}
      </div>
    </article>
  );
}
