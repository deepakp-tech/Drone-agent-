import { Component, useEffect, useState, type ReactNode } from "react";
import { get } from "./api";
import type { Health, Mode, Severity, Summary } from "./types";
import Live from "./Live";
import Explorer from "./Explorer";
import Ask from "./Ask";
import Proof from "./Proof";

const TABS = ["Live", "Explorer", "Ask", "Proof"] as const;
type Tab = (typeof TABS)[number];
export type OpenFrames = (ids: string[], label: string) => void;
export type Focus = { ids: string[]; label: string } | null;

export default function App() {
  const [tab, setTab] = useState<Tab>("Live");
  const [mode, setMode] = useState<Mode>("llm");
  const [focus, setFocus] = useState<Focus>(null);
  const health = useLoad<Health>("/health");
  const summary = useLoad<Summary>(`/summary?mode=${mode}`);
  const openFrames: OpenFrames = (ids, label) => { setFocus({ ids, label }); setTab("Explorer"); };

  return (
    <div className="mx-auto flex min-h-screen max-w-7xl flex-col gap-4 p-3 sm:p-5">
      <header className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:flex-row lg:items-center">
        <div className="flex items-center gap-2">
          <span title={health.loading ? "checking..." : health.error ? `API unreachable: ${health.error}`
              : health.data?.llm_available ? "LLM available" : "LLM unavailable: rules and fallbacks only"}
            className={`h-2.5 w-2.5 rounded-full ${health.loading ? "animate-pulse bg-slate-500" : health.error ? "bg-red-500" : health.data?.llm_available ? "bg-emerald-400" : "bg-amber-400"}`} />
          <h1 className="font-mono text-sm font-bold tracking-widest text-cyan-300 uppercase">Drone Security Analyst</h1>
          {health.loading && <span className="text-xs text-slate-500">checking...</span>}
        </div>
        <p className="flex-1 text-sm text-slate-300">
          {summary.loading ? <span className="text-slate-500">Loading summary…</span>
            : summary.error ? <span className="text-red-400">Summary unavailable: {summary.error}</span>
            : <>{summary.data?.text} <Badge>{summary.data?.source}</Badge></>}
        </p>
        <div className="flex self-start rounded-lg border border-slate-700 p-0.5 text-xs lg:self-auto">
          {(["llm", "fallback"] as Mode[]).map((m) => (
            <button key={m} onClick={() => setMode(m)}
              className={`rounded-md px-3 py-1.5 ${mode === m ? "bg-cyan-600 text-white" : "text-slate-400 hover:text-slate-200"}`}>
              {m === "llm" ? "LLM" : "Rules-only"}
            </button>
          ))}
        </div>
      </header>

      <nav className="flex gap-1 overflow-x-auto border-b border-slate-800">
        {TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm ${tab === t ? "border-cyan-400 text-cyan-300" : "border-transparent text-slate-400 hover:text-slate-200"}`}>
            {t}
          </button>
        ))}
      </nav>

      {/* Tabs stay mounted so a running replay survives a jump to Explorer; key={mode} restarts them per mode. */}
      <main className="flex-1">
        <div hidden={tab !== "Live"}><Guard><Live key={mode} mode={mode} openFrames={openFrames} /></Guard></div>
        <div hidden={tab !== "Explorer"}><Guard><Explorer key={mode} mode={mode} focus={focus} clearFocus={() => setFocus(null)} /></Guard></div>
        <div hidden={tab !== "Ask"}><Guard><Ask key={mode} mode={mode} openFrames={openFrames} /></Guard></div>
        <div hidden={tab !== "Proof"}><Guard><Proof /></Guard></div>
      </main>
    </div>
  );
}

/** Error boundaries must be classes in React. One per tab, so a render error shows a message instead of a blank app. */
class Guard extends Component<{ children: ReactNode }, { error?: Error }> {
  state: { error?: Error } = {};
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="rounded-xl border border-red-700 bg-red-950/40 p-4 text-sm text-red-300">
        Something broke, reload. <span className="text-red-400/70">({this.state.error.message})</span>
        <button onClick={() => location.reload()} className="ml-3 rounded border border-red-600 px-2 py-0.5 text-xs">Reload</button>
      </div>
    );
  }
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

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: string }) {
  const tones: Record<string, string> = {
    slate: "border-slate-600 text-slate-300", cyan: "border-cyan-700 text-cyan-300", amber: "border-amber-600 text-amber-300",
    red: "border-red-600 text-red-300", green: "border-emerald-600 text-emerald-300", violet: "border-violet-600 text-violet-300",
  };
  return <span className={`inline-block shrink-0 rounded border px-1.5 py-px font-mono text-[10px] uppercase ${tones[tone]}`}>{children}</span>;
}

/** Loading / error / empty placeholder; renders nothing when there is content to show. */
export function Status({ loading, error, empty, emptyText = "Nothing here yet." }:
  { loading?: boolean; error?: string; empty?: boolean; emptyText?: string }) {
  if (loading) return <p className="p-4 text-sm text-slate-500">Loading…</p>;
  if (error) return <p className="p-4 text-sm text-red-400">Error: {error}</p>;
  if (empty) return <p className="p-4 text-sm text-slate-500">{emptyText}</p>;
  return null;
}

export function sevClass(s: Severity): string {
  return { HIGH: "border-red-500/70 bg-red-950/40", MEDIUM: "border-amber-500/70 bg-amber-950/30", LOW: "border-sky-500/60 bg-sky-950/30" }[s];
}

export function sevTone(s: Severity): string {
  return { HIGH: "red", MEDIUM: "amber", LOW: "cyan" }[s];
}

/** Render a UTC ISO timestamp in the property timezone (rules.yaml: Asia/Kolkata). */
export const TZ = "Asia/Kolkata";
export function hhmm(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
}

export function Card({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/50">
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 px-4 py-2">
        <h2 className="text-xs font-semibold tracking-wider text-slate-400 uppercase">{title}</h2>{right}
      </div>
      {children}
    </section>
  );
}
