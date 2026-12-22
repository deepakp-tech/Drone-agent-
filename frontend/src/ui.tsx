// Shared UI pieces: tokens live in index.css (@theme); this file has badges, states, icons and text helpers.
import { useEffect, useState, type ReactNode } from "react";
import { get } from "./api";
import {
  AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed, DoorOpen, EyeOff, HelpCircle, Home, Info, Lock,
  Scale, ShieldAlert, Sparkles, Warehouse, type LucideIcon,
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

/** Prettify snake_case ids inside free text (summary sentence). */
export const prettyText = (t: string) => t.replace(/\b[a-z]+(?:_[a-z0-9]+)+\b/g, (m) => pretty(m));

export const SEV: Record<Severity, { icon: LucideIcon; tone: Tone; stripe: string; label: string }> = {
  HIGH: { icon: AlertOctagon, tone: "red", stripe: "bg-red-500", label: "High" },
  MEDIUM: { icon: AlertTriangle, tone: "amber", stripe: "bg-amber-400", label: "Medium" },
  LOW: { icon: Info, tone: "sky", stripe: "bg-sky-400", label: "Low" },
};
export const RANK: Record<Severity, number> = { LOW: 1, MEDIUM: 2, HIGH: 3 };

export const ZONE_ICON: Record<string, LucideIcon> = { main_gate: DoorOpen, garage: Warehouse, warehouse_back: Lock, dock: Home };
export function Zone({ zone }: { zone: string | null | undefined }) {
  const Icon = (zone && ZONE_ICON[zone]) || EyeOff;
  return <span className="inline-flex items-center gap-1"><Icon {...ICON} aria-hidden />{zone ? pretty(zone) : "Unobserved"}</span>;
}

type Tone = "slate" | "red" | "amber" | "sky" | "green" | "violet" | "cyan";
const TONES: Record<Tone, string> = {
  slate: "border-slate-500/60 text-slate-300",
  red: "border-red-500/40 bg-red-500/15 text-red-300",
  amber: "border-amber-400/40 bg-amber-400/15 text-amber-200",
  sky: "border-sky-400/40 bg-sky-400/15 text-sky-200",
  green: "border-emerald-400/40 bg-emerald-400/15 text-emerald-300",
  violet: "border-violet-400/40 bg-violet-400/15 text-violet-200",
  cyan: "border-cyan-400/40 bg-cyan-400/15 text-cyan-200",
};

export function Badge({ children, tone = "slate", icon: Icon, title }: { children: ReactNode; tone?: Tone; icon?: LucideIcon; title?: string }) {
  return (
    <span title={title} className={`inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-px text-[11px] leading-4 ${TONES[tone]}`}>
      {Icon && <Icon size={12} strokeWidth={1.75} aria-hidden />}{children}
    </span>
  );
}

export const SevBadge = ({ s }: { s: Severity }) => <Badge tone={SEV[s].tone} icon={SEV[s].icon}>{SEV[s].label}</Badge>;
export const RuleBadge = ({ rule }: { rule: string }) => <Badge icon={Scale} title={`Rule: ${rule}`}>{pretty(rule)}</Badge>;
export const ResolvedBadge = () => <Badge tone="green" icon={CheckCircle2}>Resolved</Badge>;
export const UnverifiedBadge = () => <Badge tone="amber" icon={HelpCircle} title="Low-confidence detection">Unverified</Badge>;
export const GuardedBadge = () => <Badge tone="sky" icon={ShieldAlert} title="AI suggestion replaced by the deterministic action guard">Guarded</Badge>;

/** "AI" (full model in the tooltip) or "Fallback" for deterministic output. */
export function SourceBadge({ source, model }: { source: string | null | undefined; model?: string | null }) {
  if (source === "llm") return <Badge tone="violet" icon={Sparkles} title={model ?? "LLM"}>AI</Badge>;
  return <Badge icon={CircleDashed} title="Deterministic fallback">Fallback</Badge>;
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-2 p-4" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-4 animate-pulse rounded bg-surface-2" style={{ width: `${90 - i * 15}%` }} />)}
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
  return <p className="flex items-center gap-2 p-4 text-sm text-red-300"><AlertOctagon {...ICON} aria-hidden />Error: {error}</p>;
}

export function Card({ title, children, right, className = "" }: { title: ReactNode; children: ReactNode; right?: ReactNode; className?: string }) {
  return (
    <section className={`flex min-h-0 flex-col rounded-lg border border-line bg-surface ${className}`}>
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
