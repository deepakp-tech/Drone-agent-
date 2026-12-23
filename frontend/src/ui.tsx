// Shared UI pieces: tokens live in index.css (@theme); this file has badges, states, icons and text helpers.
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { get } from "./api";
import {
  AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed, DoorOpen, EyeOff, HelpCircle, Home, Info, Lock,
  Scale, ShieldAlert, Sparkles, Warehouse, X, type LucideIcon, ScanSearch,
} from "lucide-react";
import type { Severity } from "./types";

export const TZ = "Asia/Kolkata"; // property timezone (rules.yaml)
export const ICON = { size: 14, strokeWidth: 1.75 } as const; // inline
export const ICON_BTN = { size: 16, strokeWidth: 1.75 } as const; // buttons and tabs

export function hhmm(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
}

/** person_loitering -> Person loitering, auto_vehicle_1 -> Vehicle #1, person_1 -> Person 1. */
export function pretty(id: string | null | undefined): string {
  if (!id) return "—";
  const auto = id.match(/^auto_([a-z]+)_(\d+)$/);
  const s = auto ? `${auto[1]} #${auto[2]}` : id.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

const KNOWN_IDS = /\b(?:main_gate|warehouse_back|person_loitering|after_hours_presence|repeat_vehicle_entry|unknown_vehicle_restricted|low_battery|altitude_out_of_band|telemetry_gap)\b/g;
/** vehicle:truck:blue:ford:f150 -> blue Ford F150 truck ("_" parts are unknown and dropped). */
const sigText = (sig: string) => {
  const [type, subtype, color, make, model] = sig.split(":").map((p) => (p === "_" ? "" : p));
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return [color, cap(make), model.toUpperCase(), subtype || type].filter(Boolean).join(" ");
};
/** Known ids inside LLM text, as words mid-sentence: main_gate -> main gate, person_1 -> person 1, auto_vehicle_2 -> vehicle #2. */
export const prettyText = (t: string) => t
  .replace(/\b(?:person|vehicle|package|animal|other)(?::[a-z0-9_]+){4}\b/g, sigText)
  .replace(/\bauto_([a-z]+)_(\d+)\b/g, "$1 #$2")
  .replace(/\b(person|vehicle)_(\d+)\b/g, "$1 $2")
  .replace(KNOWN_IDS, (m) => m.replace(/_/g, " "))
  .replace(/^[a-z]/, (c) => c.toUpperCase());

/** Per severity: tone, stripe, text (accent text only on bg/surface), card tint (12%) + border. */
export const SEV: Record<Severity, { icon: LucideIcon; tone: Tone; stripe: string; text: string; card: string; label: string }> = {
  HIGH: { icon: AlertOctagon, tone: "high", stripe: "bg-high-fill", text: "text-high", card: "bg-high/12 border-high/40", label: "High" },
  MEDIUM: { icon: AlertTriangle, tone: "medium", stripe: "bg-medium-fill", text: "text-medium", card: "bg-medium/12 border-medium/40", label: "Medium" },
  LOW: { icon: Info, tone: "low", stripe: "bg-low-fill", text: "text-low", card: "bg-low/12 border-low/40", label: "Low" },
};
export const RANK: Record<Severity, number> = { LOW: 1, MEDIUM: 2, HIGH: 3 };

export const ZONE_ICON: Record<string, LucideIcon> = { main_gate: DoorOpen, garage: Warehouse, warehouse_back: Lock, dock: Home };
export function Zone({ zone }: { zone: string | null | undefined }) {
  const Icon = (zone && ZONE_ICON[zone]) || EyeOff;
  return <span className="inline-flex items-center gap-1"><Icon {...ICON} aria-hidden />{zone ? pretty(zone) : "Unobserved"}</span>;
}

// Tinted badges: text stays fg (contrast on tints), the accent is on the border and icon.
type Tone = "neutral" | "high" | "medium" | "low" | "ok" | "ai";
const TONES: Record<Tone, [string, string]> = {
  neutral: ["border-line text-muted", "text-muted"],
  high: ["border-high/40 bg-high/12 text-fg", "text-high"],
  medium: ["border-medium/40 bg-medium/12 text-fg", "text-medium"],
  low: ["border-low/40 bg-low/12 text-fg", "text-low"],
  ok: ["border-ok/40 bg-ok/12 text-fg", "text-ok"],
  ai: ["border-ai/40 bg-ai/12 text-fg", "text-ai"],
};

export function Badge({ children, tone = "neutral", icon: Icon, title }: { children: ReactNode; tone?: Tone; icon?: LucideIcon; title?: string }) {
  return (
    <span title={title} className={`inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-px text-[11px] leading-4 ${TONES[tone][0]}`}>
      {Icon && <Icon size={12} strokeWidth={1.75} className={TONES[tone][1]} aria-hidden />}{children}
    </span>
  );
}

export const SevBadge = ({ s }: { s: Severity }) => <Badge tone={SEV[s].tone} icon={SEV[s].icon}>{SEV[s].label}</Badge>;
export const RuleBadge = ({ rule }: { rule: string }) => <Badge icon={Scale} title={`Rule: ${rule}`}>{pretty(rule)}</Badge>;
export const ResolvedBadge = () => <Badge tone="ok" icon={CheckCircle2}>Resolved</Badge>;
export const UnverifiedBadge = () => <Badge tone="medium" icon={HelpCircle} title="Low-confidence detection">Unverified</Badge>;
export const GuardedBadge = () => <Badge tone="low" icon={ShieldAlert} title="AI suggestion replaced by the deterministic action guard">Guarded</Badge>;

/** "AI" (full model in the tooltip) or "Fallback" for deterministic output. */
export function SourceBadge({ source, model }: { source: string | null | undefined; model?: string | null }) {
  if (source === "llm") return <Badge tone="ai" icon={Sparkles} title={model ?? "LLM"}>AI</Badge>;
  if (source === "rules") return <Badge icon={Scale} title="Deterministic intent router">Rules</Badge>;
  if (source === "vision") return <Badge tone="ai" icon={ScanSearch} title="Box from an offline vision LLM, not a trained detector">Vision</Badge>;
  return <Badge icon={CircleDashed} title="Deterministic fallback">Fallback</Badge>;
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-2 p-4" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-4 animate-pulse rounded bg-surface" style={{ width: `${90 - i * 15}%` }} />)}
    </div>
  );
}

export function Empty({ icon: Icon, title, hint }: { icon: LucideIcon; title: string; hint?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 p-6 text-center text-muted">
      <Icon size={20} strokeWidth={1.75} aria-hidden />
      <p className="text-sm text-fg">{title}</p>
      {hint && <p className="text-xs">{hint}</p>}
    </div>
  );
}

export function ErrorNote({ error }: { error: string }) {
  return <p className="flex items-center gap-2 p-4 text-sm text-fg"><AlertOctagon {...ICON} className="text-high" aria-hidden />Error: {error}</p>;
}

export function Card({ title, children, right, className = "" }: { title: ReactNode; children: ReactNode; right?: ReactNode; className?: string }) {
  return (
    <section className={`lift flex min-h-0 flex-col rounded-lg border border-line bg-raised ${className}`}>
      <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2">
        <h2 className="text-xs font-semibold text-muted">{title}</h2>{right}
      </div>
      {children}
    </section>
  );
}

export function Chip({ active, onClick, children }: { active?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button onClick={onClick} aria-pressed={active}
      className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs ${active ? "border-primary bg-primary text-on-primary" : "border-line text-muted hover:text-fg"}`}>
      {children}
    </button>
  );
}

/** GET a path whenever it changes; reload() refetches. */
export function useLoad<T>(path: string) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  const [n, setN] = useState(0);
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: undefined }));
    get<T>(path).then((data) => live && setState({ data, loading: false }),
      (e: Error) => live && setState({ error: e.message, loading: false }));
    return () => { live = false; };
  }, [path, n]);
  return { ...state, reload: () => setN((x) => x + 1) };
}

export type Theme = "dark" | "light";
const root = () => document.documentElement;
const subscribe = (cb: () => void) => {
  const o = new MutationObserver(cb);
  o.observe(root(), { attributes: true, attributeFilter: ["data-theme"] });
  return () => o.disconnect();
};
/** Current theme (set before paint by index.html) and a toggle that remembers the choice. */
export function useTheme(): [Theme, () => void] {
  const theme = useSyncExternalStore(subscribe, () => (root().dataset.theme as Theme) ?? "dark");
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    root().dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch { /* storage blocked: theme still applies for this visit */ }
  };
  return [theme, toggle];
}
/** A token's value for SVG/Recharts attributes (call inside a component that uses useTheme, so it re-reads). */
export const tok = (name: string) => getComputedStyle(root()).getPropertyValue(`--${name}`).trim();

/** Small text button that copies `text` and says "Copied" for a moment. */
export function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  const copy = () => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }, () => {});
  return <button onClick={copy} className="text-xs text-primary-text hover:underline">{done ? "Copied" : label}</button>;
}

/** Native modal dialog: Esc and a backdrop click close it, focus stays inside while open. */
export function Modal({ open, close, title, children }: { open: boolean; close: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (open && !d?.open) d?.showModal();
    if (!open && d?.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={close} onClick={(e) => e.target === ref.current && close()} aria-label={title}
      className="lift m-auto max-h-[85dvh] w-[min(640px,calc(100vw-2rem))] rounded-lg border border-line bg-raised p-0 text-fg backdrop:bg-black/60">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <h2 className="text-base font-semibold">{title}</h2>
        <button onClick={close} aria-label="Close" className="rounded p-1 text-muted hover:text-fg"><X {...ICON_BTN} aria-hidden /></button>
      </div>
      <div className="flex flex-col gap-4 p-4 text-sm leading-relaxed">{children}</div>
    </dialog>
  );
}
