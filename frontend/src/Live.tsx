import { useEffect, useRef, useState } from "react";
import {
  BatteryWarning, BellRing, Car, CheckCircle2, ChevronsRight, Gauge, Mountain, Pause, Play, RefreshCw,
  RotateCcw, Scale, SkipForward, Truck, TrendingUp, User, WifiOff, X, type LucideIcon,
} from "lucide-react";
import type { Alert, Feed, Mode, TelemetryData } from "./types";
import type { OpenFrames } from "./App";
import { KEY_MOMENTS, type LogEntry, type Player } from "./player";
import SiteMap from "./SiteMap";
import TelemetryStrip from "./TelemetryStrip";
import VideoPanel from "./VideoPanel";
import {
  Badge, Card, Chip, Empty, ErrorNote, GuardedBadge, ICON, ICON_BTN, ResolvedBadge, RuleBadge, SEV, Skeleton,
  SourceBadge, TZ, UnverifiedBadge, Zone, hhmm, pretty, prettyText, useLoad,
} from "./ui";

const DRONE_RULES = new Set(["telemetry_gap", "low_battery", "altitude_out_of_band"]);
const RULE_ICON: Record<string, LucideIcon> = { telemetry_gap: WifiOff, low_battery: BatteryWarning, altitude_out_of_band: Mountain };
const FILTERS = ["All", "Alerts", "People", "Vehicles", "Drone"] as const;
type Filter = (typeof FILTERS)[number];
const ms = (iso: string) => new Date(iso).getTime();
const hhmmss = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ }); // clip feed: events a second apart

type LiveProps = { player: Player; mode: Mode; feed: Feed; selected?: Alert; openAlert: (a: Alert) => void };

export default function Live({ player: p, mode, feed, selected, openAlert }: LiveProps) {
  const [zone, setZone] = useState<string | null>(null); // site-map click filters the log
  if (p.loading) return <Card title="Replay"><Skeleton rows={6} /></Card>;
  if (p.error) return <Card title="Replay"><ErrorNote error={p.error} /></Card>;
  return (
    <div className="flex flex-col gap-3 md:h-full">
      <Controls p={p} moments={feed === "sim"} />
      {feed === "clip" ? <VideoPanel p={p} />
        : <MapPanel p={p} mode={mode} feed={feed} selected={selected} zone={zone} setZone={setZone} openAlert={openAlert} />}
      <Log p={p} zone={zone} clearZone={() => setZone(null)} selected={selected} seek={feed === "clip" ? p.seekMs : undefined} />
    </div>
  );
}

type MapProps = Omit<LiveProps, "player"> & { p: Player; zone: string | null; setZone: (z: string | null) => void };

/** Site plan and telemetry strip side by side on wide screens; stacked on mobile, with the charts collapsible. */
function MapPanel({ p, mode, feed, selected, zone, setZone, openAlert }: MapProps) {
  const tel = useLoad<TelemetryData>(`/telemetry?mode=${mode}&feed=${feed}`);
  const [charts] = useState(() => matchMedia("(min-width: 768px)").matches); // initial only; <details> toggles itself
  return (
    <Card title="Map" right={<span className="hidden text-[11px] text-muted sm:inline">Click a zone to filter the log, a pin to open its alert, a chart to seek</span>} className="shrink-0">
      {tel.loading ? <div className="p-3"><Skeleton rows={4} /></div> : tel.error || !tel.data ? <div className="p-3"><ErrorNote error={tel.error ?? "no data"} /></div> : (
        <div className="flex flex-col gap-2 p-2 lg:flex-row lg:items-center">
          <div className="lg:w-[340px] lg:shrink-0"><SiteMap p={p} tel={tel.data} selected={selected} zone={zone} setZone={setZone} openAlert={openAlert} /></div>
          <details open={charts} className="min-w-0 flex-1">
            <summary className="cursor-pointer px-1 py-1 text-xs font-semibold text-muted md:hidden">Telemetry charts</summary>
            <TelemetryStrip p={p} tel={tel.data} />
          </details>
        </div>
      )}
    </Card>
  );
}

function Controls({ p, moments }: { p: Player; moments: boolean }) {
  const start = p.evs.length ? ms(p.evs[0].ts) : 0, end = p.evs.length ? ms(p.evs[p.evs.length - 1].ts) : 1;
  const pos = (iso: string) => `${((ms(iso) - start) / (end - start)) * 100}%`;
  const btn = "inline-flex items-center gap-2 rounded-md border border-line px-3 py-1.5 text-sm text-fg hover:bg-raised";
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
      {moments && <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-muted">Key moments:</span>
        {KEY_MOMENTS.map((m) => <Chip key={m} onClick={() => p.jump(m)}><ChevronsRight {...ICON} aria-hidden /><span className="font-mono">{m}</span></Chip>)}
      </div>}
      <div className="relative h-7 cursor-pointer rounded bg-raised" role="slider" aria-label="Replay timeline" aria-valuenow={p.idx} aria-valuemax={p.evs.length}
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

function Log({ p, zone, clearZone, selected, seek }: { p: Player; zone: string | null; clearZone: () => void; selected?: Alert; seek?: (t: number) => void }) {
  const [filter, setFilter] = useState<Filter>("All");
  const box = useRef<HTMLDivElement>(null);
  const rows = p.log.filter((e) => matches(e, filter) && (!zone || e.ev.payload.zone === zone));
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [rows.length]);
  return (
    <Card className="md:min-h-0 md:flex-1" title={`Log (${rows.length})`}>
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="flex flex-wrap gap-1.5 border-b border-line px-3 py-2">
          {FILTERS.map((f) => <Chip key={f} active={filter === f} onClick={() => setFilter(f)}>{f}</Chip>)}
          {zone && <Chip active onClick={clearZone}>Zone: {pretty(zone)}<X {...ICON} aria-label="Clear zone filter" /></Chip>}
        </div>
        <div ref={box} className="max-h-[60vh] min-h-0 flex-1 overflow-y-auto px-3 py-1 text-sm leading-normal md:max-h-none">
          {!rows.length && <Empty icon={Play} title={p.idx ? "No events match this filter" : "Nothing replayed yet"} hint={p.idx ? "Pick another filter." : "Press Play or jump to a key moment."} />}
          {rows.map((e) => <LogRow key={e.i} e={e} hl={!!selected && related(e, selected)} seek={seek} />)}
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

/** Log lines of the selected alert: its own events, and sightings of its entity in its zone. */
function related({ ev }: LogEntry, a: Alert): boolean {
  if (ev.kind !== "log") return ev.payload.id === a.id;
  return !!a.entity_id && ev.payload.entity_id === a.entity_id && ev.payload.zone === a.zone;
}

function LogRow({ e: { ev, escalated }, hl, seek }: { e: LogEntry; hl: boolean; seek?: (t: number) => void }) {
  let Icon: LucideIcon | null, text: string, tone = "text-muted";
  if (ev.kind === "log") {
    const [type, subtype] = (ev.payload.signature ?? "").split(":");
    Icon = type === "person" ? User : type === "vehicle" ? (subtype === "car" ? Car : Truck) : null;
    text = ev.payload.text.replace(/, \d\d:\d\d\.$/, "");
  } else {
    const a = ev.payload;
    tone = ev.kind === "resolved" ? "text-ok" : SEV[a.severity].text;
    Icon = ev.kind === "resolved" ? CheckCircle2 : RULE_ICON[a.rule_id] ?? (ev.kind === "alert" ? BellRing : escalated ? TrendingUp : RefreshCw);
    const label = ev.kind === "alert" ? `New ${SEV[a.severity].label.toLowerCase()} alert` : ev.kind === "resolved" ? "Resolved"
      : escalated ? `Escalated to ${SEV[a.severity].label.toLowerCase()}` : "Re-notified";
    text = `${label}: ${a.message}${a.unverified ? " (unverified)" : ""}`;
  }
  return (
    <div {...(seek && { role: "button", tabIndex: 0, title: "Seek the video here", onClick: () => seek(ms(ev.ts)), onKeyDown: (k: { key: string }) => k.key === "Enter" && seek(ms(ev.ts)) })}
      className={`flex items-start gap-2 border-b border-line/70 py-1.5 ${seek ? "cursor-pointer hover:bg-raised" : ""} ${hl ? "-mx-3 border-l-2 border-l-fg bg-raised px-3" : ""}`}>
      <span className="shrink-0 font-mono text-xs leading-5 text-muted">{seek ? hhmmss(ev.ts) : hhmm(ev.ts)}</span>
      <span className={`mt-0.5 w-3.5 shrink-0 ${tone}`}>{Icon && <Icon {...ICON} aria-hidden />}</span>
      <span className="flex-1 text-fg">{text}</span>
      {ev.kind === "log" ? <SourceBadge source={ev.payload.source} /> : <Badge icon={Scale} title={`Rule: ${ev.payload.rule_id}`}>Rule</Badge>}
    </div>
  );
}

type CardProps = { a: Alert; escalated?: boolean; openFrames?: OpenFrames; onOpen?: () => void; unread?: boolean };

export function AlertCard({ a, escalated, openFrames, onOpen, unread }: CardProps) {
  const resolved = a.status === "resolved";
  const Icon = resolved ? CheckCircle2 : SEV[a.severity].icon;
  const open = onOpen && { role: "button", tabIndex: 0, onClick: onOpen, onKeyDown: (e: { key: string }) => e.key === "Enter" && onOpen() };
  return (
    <article data-alert-card {...open} aria-label={onOpen ? `Open alert: ${a.message}` : undefined}
      className={`relative shrink-0 overflow-hidden rounded-md border py-3 pr-3 pl-4 ${resolved ? "border-line bg-surface" : SEV[a.severity].card} ${escalated && !resolved ? "escalate" : ""} ${onOpen ? "cursor-pointer hover:brightness-110 focus-visible:outline-2 focus-visible:outline-primary" : ""}`}>
      <span className={`absolute inset-y-0 left-0 w-1 ${resolved ? "bg-line" : SEV[a.severity].stripe}`} aria-hidden />
      <div className="flex items-start gap-2">
        <Icon {...ICON_BTN} className={`mt-0.5 shrink-0 ${resolved ? "text-ok" : SEV[a.severity].text}`} aria-label={resolved ? "Resolved" : SEV[a.severity].label} />
        <h3 className={`flex-1 font-semibold ${resolved ? "text-muted" : "text-fg"}`}>
          {unread && <span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-primary align-middle" title="Not opened yet" aria-label="Unread" />}{a.message}
        </h3>
        <span className="shrink-0 font-mono text-xs text-muted">{hhmm(a.first_ts)}{a.last_ts !== a.first_ts && `–${hhmm(a.last_ts)}`}</span>
      </div>
      {a.suggested_action && (
        <div className={`mt-2 flex gap-2 rounded px-3 py-2 text-sm ${resolved ? "bg-raised" : "bg-surface"}`}>
          <span className="shrink-0 font-semibold text-fg">{resolved ? "Was:" : "Do now:"}</span><span className={resolved ? "text-muted" : "text-fg"}>{prettyText(a.suggested_action)}</span>
        </div>
      )}
      {a.explanation && <p className="mt-2 text-sm text-muted">{prettyText(a.explanation)}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
        {escalated && <Badge tone="high" icon={TrendingUp}>Escalated</Badge>}
        {resolved && <ResolvedBadge />}
        <RuleBadge rule={a.rule_id} />
        {!!a.unverified && <UnverifiedBadge />}
        {!!a.action_guarded && <GuardedBadge />}
        {a.enrichment_source && <SourceBadge source={a.enrichment_source} model={a.enrichment_model} />}
        <Zone zone={a.zone} />
        {a.entity_id && <span>· {pretty(a.entity_id)}</span>}
        {a.occurrences > 1 && <span>· seen {a.occurrences}×</span>}
        {openFrames && a.frame_ids.length > 0 && (
          <button onClick={(e) => { e.stopPropagation(); openFrames(a.frame_ids, `${pretty(a.rule_id)} (${a.id})`); }} className="ml-auto text-fg underline underline-offset-2 hover:text-primary">
            View {a.frame_ids.length} frame{a.frame_ids.length > 1 ? "s" : ""}
          </button>
        )}
      </div>
    </article>
  );
}
