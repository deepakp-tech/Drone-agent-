import { Component, Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, BatteryWarning, Bell, BookOpen, ChevronDown, FlaskConical, Moon, Radio, Scale, Search, ShieldCheck, Sparkles, Sun, Video, Waypoints, type LucideIcon } from "lucide-react";
import type { Alert, Captions, Feed, Health, Mode, Severity, Summary, Tracks } from "./types";
import { get, onFallback } from "./api";
import { ICON, ICON_BTN, Modal, SEV, SourceBadge, Zone, hhmm, pretty, prettyText, useLoad, useTheme } from "./ui";
import { opsMin, opsOf, usePlayer, type Player } from "./player";
import Live from "./Live";
import Explorer from "./Explorer";
import Rail from "./Rail";
import Logo from "./Logo";
import Proof from "./Proof";
import Simulator from "./Simulator";
import { boxesNote } from "./VideoPanel";

const TABS: [string, string, LucideIcon][] = [["live", "Live", Radio], ["explorer", "Explorer", Search], ["simulator", "Simulator", FlaskConical], ["proof", "Proof & Scorecard", ShieldCheck]];
const LINK = new URLSearchParams(location.search); // deep link ?alert=<id>&t=<HH:MM>&tab=<tab>; unknown values are ignored
const SHORTCUTS = [["Space", "Play / pause the replay"], ["← / →", "Step back / forward one event"], ["N / P", "Next / previous alert"],
  ["/", "Ask the analyst"], ["?", "This help"], ["Esc", "Close a dialog"]];
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;
export type OpenFrames = (ids: string[], label: string) => void;
export type Focus = { ids: string[]; label: string } | null;

export default function App() {
  const [tab, setTab] = useState(() => TABS.find(([t]) => t === LINK.get("tab"))?.[0] ?? "live");
  const [mode, setMode] = useState<Mode>("llm");
  const [feed, setFeed] = useState<Feed>("sim");
  const [focus, setFocus] = useState<Focus>(null);
  const [railOpen, setRailOpen] = useState(() => matchMedia("(min-width: 768px)").matches);
  const [seen, setSeen] = useState<Set<string>>(new Set()); // alert ids the user has opened
  const [selected, setSelected] = useState<string | null>(null); // alert open in the rail; map and log highlight it
  const player = usePlayer(mode, feed);
  const unread = player.order.filter((id) => !seen.has(id)).length;
  const openFrames: OpenFrames = (ids, label) => { setFocus({ ids, label }); setTab("explorer"); if (!matchMedia("(min-width: 768px)").matches) setRailOpen(false); };
  const openAlert = (a: Alert) => { player.seekMs(new Date(a.first_ts).getTime()); setSelected(a.id); setRailOpen(true); setSeen((s) => new Set(s).add(a.id)); };
  const switchMode = (m: Mode) => { setMode(m); setSeen(new Set()); setSelected(null); };
  const switchFeed = (f: Feed) => { setFeed(f); setFocus(null); setSeen(new Set()); setSelected(null); };
  const share = (id: string) => `${location.origin}${location.pathname}?alert=${id}${player.now ? `&t=${hhmm(player.now)}` : ""}&tab=${tab}`;
  const [ask, setAsk] = useState(0); // bumped by "/" to focus the question box
  const [help, setHelp] = useState(false);
  useEffect(() => { // rebound every render, so it always sees the latest state
    const on = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || el.closest("input, textarea, select, [contenteditable=true], dialog")) return;
      if (e.key === " " && el.closest("button, a, summary, [role=button]")) return;
      const firsts = player.evs.flatMap((ev) => (ev.kind === "alert" ? [ev.payload] : []));
      const at = firsts.findIndex((a) => a.id === selected), go = (i: number) => firsts[i] && openAlert(firsts[i]);
      const fn = {
        " ": player.toggle, ArrowRight: player.step, ArrowLeft: player.back, n: () => go(at + 1), p: () => go((at < 0 ? firsts.length : at) - 1),
        "/": () => { setRailOpen(true); setAsk((n) => n + 1); }, "?": () => setHelp(true),
      }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
      if (fn) { e.preventDefault(); fn(); }
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  });
  const restored = useRef(false);
  useEffect(() => { // apply the deep link once, when the replay events first arrive
    if (restored.current || !player.evs.length) return;
    restored.current = true;
    const t = LINK.get("t") ?? "", ev = player.evs.find((e) => e.kind === "alert" && e.payload.id === LINK.get("alert"));
    const a = ev?.payload as Alert | undefined;
    if (a) openAlert(a);
    if (HHMM.test(t) && (!a || opsOf(t) > opsMin(a.first_ts))) player.jump(t);
  }, [player.evs]);

  return (
    <div className="mx-auto flex max-w-[1440px] flex-col gap-3 p-3 md:h-dvh md:p-4">
      <StatusStrip player={player} mode={mode} setMode={switchMode} feed={feed} setFeed={switchFeed} bell={
        <button onClick={() => setRailOpen((o) => !o)} aria-label={`Alerts panel, ${unread} unread`} aria-expanded={railOpen}
          className="lift relative shrink-0 rounded-md border border-line bg-raised p-1.5 text-muted hover:text-fg">
          <Bell {...ICON_BTN} aria-hidden />
          {!!unread && <span className="absolute -top-1.5 -right-1.5 min-w-4 rounded-full bg-high-fill px-1 text-center text-[10px] leading-4 font-semibold text-on-fill">{unread}</span>}
        </button>} />
      <DaySummary mode={mode} feed={feed} />
      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-3">
          <nav className="no-scrollbar flex shrink-0 gap-1 overflow-x-auto border-b border-line" role="tablist">
            {TABS.map(([t, label, Icon]) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={`-mb-px inline-flex items-center gap-2 border-b-2 px-4 py-2 text-sm ${tab === t ? "border-primary text-primary-text" : "border-transparent text-muted hover:text-fg"}`}>
                <Icon {...ICON_BTN} aria-hidden /><span className="whitespace-nowrap">{label}</span>
              </button>
            ))}
          </nav>
          {/* Views stay mounted so the replay survives a jump to Explorer; key={mode} resets the others per mode. */}
          <main className="min-h-0 flex-1">
            <div hidden={tab !== "live"} className="h-full"><Guard><Live player={player} mode={mode} feed={feed} selected={selected ? player.alerts[selected] : undefined} openAlert={openAlert} /></Guard></div>
            <div hidden={tab !== "explorer"} className="h-full overflow-y-auto"><Guard><Explorer key={`${feed}-${mode}`} mode={mode} feed={feed} focus={focus} clearFocus={() => setFocus(null)} /></Guard></div>
            <div hidden={tab !== "simulator"} className="h-full overflow-y-auto"><Guard><Simulator /></Guard></div>
            <div hidden={tab !== "proof"} className="h-full overflow-y-auto"><Guard><Proof /></Guard></div>
          </main>
          <Modal open={help} close={() => setHelp(false)} title="Keyboard shortcuts">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
              {SHORTCUTS.map(([k, d]) => <Fragment key={k}><dt><kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-xs">{k}</kbd></dt><dd>{d}</dd></Fragment>)}
            </dl>
            <p className="text-xs text-muted">Keys are ignored while typing in a field or with Ctrl, Cmd or Alt held. Space on a focused button presses that button.</p>
          </Modal>
        </div>
        <Guard><Rail p={player} mode={mode} feed={feed} openFrames={openFrames} share={share} ask={ask} open={railOpen} close={() => setRailOpen(false)}
          seen={seen} markSeen={(id) => setSeen((s) => new Set(s).add(id))} selected={selected} setSelected={setSelected} /></Guard>
      </div>
    </div>
  );
}

const AI_DOWN = "AI unavailable (rate limit/error). Alerts unaffected: rules still decide.";
/** AI status: /health every 30 s, plus any live call that came back from a fallback. Toasts on each change. */
function useAi() {
  const [s, setS] = useState<{ ok: boolean | null; unreachable?: boolean; toast?: string }>({ ok: null });
  useEffect(() => {
    const set = (ok: boolean, unreachable = false) => setS((p) => p.ok === ok
      ? { ...p, unreachable }
      : { ok, unreachable, toast: !ok ? AI_DOWN : p.ok === false ? "AI restored" : undefined });
    const check = () => get<Health>("/health").then((h) => set(h.llm_available), () => set(false, true));
    check();
    const id = setInterval(check, 30_000), off = onFallback(() => set(false));
    return () => { clearInterval(id); off(); };
  }, []);
  useEffect(() => {
    if (!s.toast) return;
    const id = setTimeout(() => setS((p) => ({ ...p, toast: undefined })), 6000);
    return () => clearTimeout(id);
  }, [s.toast]);
  return s;
}

type StripProps = { player: Player; mode: Mode; setMode: (m: Mode) => void; feed: Feed; setFeed: (f: Feed) => void; bell: ReactNode };

function StatusStrip({ player, mode, setMode, feed, setFeed, bell }: StripProps) {
  const ai = useAi();
  const open = Object.values(player.alerts).filter((a) => a.status !== "resolved");
  const count = (s: Severity) => open.filter((a) => a.severity === s).length;
  const t = player.telemetry;
  const dot = ai.ok === null ? "animate-pulse bg-low-fill" : ai.ok ? "bg-ok-fill" : "bg-medium-fill";
  return (
    <header className="@container lift flex shrink-0 flex-wrap items-center gap-x-2 gap-y-2 xl:flex-nowrap rounded-lg border border-line bg-raised px-4 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2 xl:shrink-0 xl:flex-nowrap">
        <Logo />
        <h1 className="font-semibold whitespace-nowrap text-fg">Drone Security Analyst</h1>
        <span className={`h-2 w-2 rounded-full ${dot}`} title={ai.ok ? "AI online" : "AI offline, rules only"} aria-hidden />
        <span className="text-xs text-muted max-2xl:sr-only">{ai.ok === null ? "checking..." : ai.unreachable ? "API unreachable" : ai.ok ? "AI online" : ""}</span>
        {ai.ok === false && <span className="inline-flex items-center gap-1 rounded-full border border-medium/40 bg-medium/12 px-2 py-0.5 text-xs whitespace-nowrap text-fg" title="AI unavailable: alerts still come from the rules">
          <AlertTriangle {...ICON} className="text-medium" aria-hidden />Degraded: rules-only</span>}
      </div>
      <div className="flex shrink-0 items-center gap-2" title="Simulated time (property timezone)">
        {player.playing && <span className="flex items-center gap-1 text-xs font-semibold text-high"><span className="h-2 w-2 animate-pulse rounded-full bg-high-fill" />LIVE</span>}
        <span className="font-mono text-fg">{player.now ? hhmm(player.now) : "--:--"}</span>
      </div>
      <div className="flex min-w-0 items-center gap-2 text-xs whitespace-nowrap text-muted" title={t ? `Drone ${pretty(t.state)}, ${pretty(t.zone)}, battery ${Math.round(t.battery)}%` : "Drone, from the latest telemetry"}>
        {t ? <>
          <span className="truncate text-fg">{pretty(t.state)}</span><span className="min-w-0 truncate"><Zone zone={t.zone} /></span>
          <span className="flex shrink-0 items-center gap-1">
            {t.battery < 20 && <BatteryWarning {...ICON} className="text-high" aria-label="Low battery" />}
            <span className="h-1.5 w-12 overflow-hidden rounded bg-surface"><span className={`block h-full ${t.battery < 20 ? "bg-high-fill" : t.battery < 50 ? "bg-medium-fill" : "bg-ok-fill"}`} style={{ width: `${t.battery}%` }} /></span>
            <span className="font-mono text-fg">{Math.round(t.battery)}%</span>
          </span>
        </> : <span className="truncate">Drone: no telemetry yet</span>}
      </div>
      <div className="flex shrink-0 items-center gap-1.5 text-xs whitespace-nowrap">
        {(["HIGH", "MEDIUM", "LOW"] as Severity[]).map((s) => {
          const Icon = SEV[s].icon;
          return <span key={s} title={`Open ${SEV[s].label} alerts`} className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 ${count(s) ? `${SEV[s].card} text-fg` : "border-line text-muted"}`}><Icon {...ICON} className={count(s) ? SEV[s].text : ""} aria-hidden />{s === "MEDIUM" ? "MED" : s} {count(s)}</span>;
        })}
        <span className="rounded border border-line px-2 py-0.5 text-muted">Open {open.length}</span>
      </div>
      <Segmented label="Feed" value={feed} set={setFeed} className="ml-auto"
        options={[["sim", "Simulated feed", Waypoints], ["clip", "Real clip", Video]]} />
      <Segmented label="Mode" value={mode} set={setMode} options={[["llm", "LLM", Sparkles], ["fallback", "Rules-only", Scale]]} />
      <About />
      <ThemeToggle />
      {bell}
      <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 left-4 z-50 flex justify-end">
        {ai.toast && <p className="lift rounded-lg border border-line-strong bg-raised px-4 py-3 text-sm text-fg">{ai.toast}</p>}
      </div>
    </header>
  );
}

/** Toggle group: icon + text when the header is 1500px+ wide, icon only (name in tooltip and aria-label) below. */
function Segmented<T extends string>({ label, value, set, options, className = "" }:
  { label: string; value: T; set: (v: T) => void; options: [T, string, LucideIcon][]; className?: string }) {
  return (
    <div className={`flex shrink-0 rounded-md border border-line p-0.5 text-xs ${className}`} role="group" aria-label={label}>
      {options.map(([v, text, Icon]) => (
        <button key={v} onClick={() => set(v)} aria-pressed={value === v} title={text} aria-label={text}
          className={`inline-flex items-center gap-1.5 rounded px-2 py-1 whitespace-nowrap ${value === v ? "bg-primary font-semibold text-on-primary" : "text-muted hover:text-fg"}`}>
          <Icon size={14} strokeWidth={1.75} className="@min-[1500px]:hidden" aria-hidden /><span className="@max-[1499px]:hidden">{text}</span>
        </button>
      ))}
    </div>
  );
}

function DaySummary({ mode, feed }: { mode: Mode; feed: Feed }) {
  const summary = useLoad<Summary>(`/summary?mode=${mode}&feed=${feed}`);
  return (
    <details className="group shrink-0 rounded-lg border border-line bg-raised px-4 py-2 text-sm">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-semibold text-muted">
        <ChevronDown {...ICON} className="transition group-open:rotate-180" aria-hidden />Day summary
        {summary.data && <SourceBadge source={summary.data.source} model={summary.data.llm_model} />}
      </summary>
      <p className="mt-2 leading-relaxed text-fg">
        {summary.loading ? <span className="text-muted">Loading summary…</span> : summary.error ? <span className="text-high">Summary unavailable: {summary.error}</span> : prettyText(summary.data?.text ?? "")}
      </p>
    </details>
  );
}

const ABOUT: [string, string[]][] = [
  ["The data", [
    "Simulated feed: text, not video. One scenario file covers 22 to 23 December at one property (Asia/Kolkata time).",
    "Video frames are short text descriptions, such as \"person_1 standing at main gate\". Telemetry readings give the drone's zone, altitude, battery and flight state.",
    "The scenario includes one malformed frame (rejected) and one frame whose text tries to tell the system to suppress alerts (no effect).",
  ]],
  ["Real clip feed", [
    "A 24-second aerial clip (seconds 10 to 34) of a truck at a warehouse entrance.",
    "Each second of video became one frame description, captioned once, offline; nothing is captioned while the app runs. The same pipeline and rules then process those descriptions.",
    "Simulation assumption: clip mapped to Warehouse back at night so after-hours rules apply.",
    "Boxes from Gemini vision (offline), ids from a simple IoU tracker: each tracked object alerts once. A box the tracker loses (camera pan, a car driving past) gets a new id.",
  ]],
  ["Rules decide", [
    "Every alert comes from a fixed rule in rules.yaml: loitering, after-hours presence, repeat vehicle, unknown vehicle in a restricted zone, low battery, altitude out of band, telemetry gap.",
    "Severity, dedup per visit, escalation, re-notify and resolve are plain code. The same scenario always gives the same alerts.",
  ]],
  ["What AI does", [
    "Reads each frame description into structured detections, explains alerts and suggests an operator action, writes the day summary and answers questions.",
    "Each AI step has a deterministic fallback with the same output shape. Rules-only mode shows that fallback, and its alerts match LLM mode (see Proof & Scorecard).",
  ]],
  ["Guardrails", [
    "AI cannot create, delay, suppress or change the severity of an alert.",
    "Raw frame text reaches only the perception step. Later prompts and question tools see structured fields only.",
    "AI output must match a fixed schema or the fallback is used. Low-confidence detections still alert, marked unverified.",
    "Questions and the Simulator are rate-limited, with a daily AI budget; past it, the fallback answers.",
  ]],
  ["Known limits", [
    "Text frames stand in for video; there is no real object detection. The real clip is captioned once, offline, not live.",
    "People without a track id are matched by description only. Total silence from the drone needs a heartbeat timer, which is not built.",
    "Dwell is a lower bound: time the drone did not watch a zone is not counted as absence.",
    "One drone, no sign-in. Acknowledge and Resolve are not saved. LLM mode replays stored AI answers; the Simulator runs one frame on a fresh, empty pipeline.",
  ]],
];

const CLIP_URL = "https://www.pexels.com/video/aerial-view-of-truck-at-warehouse-entrance-39966869/";

function About() {
  const [open, setOpen] = useState(false);
  const caps = useLoad<Captions>("/clip/captions.json");
  const tracks = useLoad<Tracks>("/clip/tracks.json");
  return (
    <>
      <button onClick={() => setOpen(true)} aria-label="About the data" title="About the data"
        className="lift shrink-0 rounded-md border border-line bg-raised p-1.5 text-muted hover:text-fg"><BookOpen {...ICON_BTN} aria-hidden /></button>
      <Modal open={open} close={() => setOpen(false)} title="About the data">
        {ABOUT.map(([h, items]) => (
          h === "Real clip feed" ? <section key={h}>
            <h3 className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{h}</h3>
            <ul className="list-disc space-y-1 pl-5">
              {items.map((t) => <li key={t}>{t}</li>)}
              <li>Captions generated offline by {caps.data?.model ?? "Gemini"}.</li>
              <li>{boxesNote(tracks.data?.model)} The boxes, not the captions, feed perception for this feed.</li>
              <li>Zone from geometry: a box whose centre is inside the hand-set Warehouse back outline is in the restricted zone, anything else is on the street (unrestricted). Nothing is dropped: every box is logged, indexed and drawn. Known limit: the outline is fixed while the camera drifts, so near its edge a box can land in the wrong zone.</li>
              <li>Video: <a href={CLIP_URL} target="_blank" rel="noreferrer" className="text-primary-text underline underline-offset-2">“Aerial View of Truck at Warehouse Entrance”</a> by{" "}
                <a href="https://www.pexels.com/@domicreativo/" target="_blank" rel="noreferrer" className="text-primary-text underline underline-offset-2">Michael Rocha Mendez</a> on Pexels (free licence).</li>
            </ul>
          </section> :
          <section key={h}>
            <h3 className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{h}</h3>
            <ul className="list-disc space-y-1 pl-5">{items.map((t) => <li key={t}>{t}</li>)}</ul>
          </section>
        ))}
      </Modal>
    </>
  );
}

function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const Icon = theme === "dark" ? Sun : Moon;
  return (
    <button onClick={toggle} title={`Switch to ${theme === "dark" ? "Ocean breeze" : "Deep sea"}`} aria-label={`Theme: ${theme === "dark" ? "Deep sea" : "Ocean breeze"}. Switch to ${theme === "dark" ? "Ocean breeze" : "Deep sea"}`}
      className="lift shrink-0 rounded-md border border-line bg-raised p-1.5 text-muted hover:text-fg"><Icon {...ICON_BTN} aria-hidden /></button>
  );
}

/** Error boundaries must be classes in React. One per tab, so a render error shows a message instead of a blank app. */
class Guard extends Component<{ children: ReactNode }, { error?: Error }> {
  state: { error?: Error } = {};
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="rounded-lg border border-high/40 bg-high/12 p-4 text-sm text-fg">
        Something broke, reload. <span className="text-muted">({this.state.error.message})</span>
        <button onClick={() => location.reload()} className="ml-3 rounded border border-high/60 px-2 py-0.5 text-xs">Reload</button>
      </div>
    );
  }
}
