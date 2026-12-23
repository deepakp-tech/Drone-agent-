// Right rail: alerts and the analyst chat. 400px column on desktop, full-screen sheet on mobile.
import { useEffect, useRef, useState } from "react";
import { ChevronDown, ShieldCheck, X } from "lucide-react";
import type { Feed, Mode } from "./types";
import type { OpenFrames } from "./App";
import type { Player } from "./player";
import { AlertCard } from "./Live";
import Ask from "./Ask";
import AlertDetail from "./AlertDetail";
import { Empty, ICON, ICON_BTN, RANK } from "./ui";

type Props = {
  p: Player; mode: Mode; feed: Feed; openFrames: OpenFrames; share: (id: string) => string; ask: number; open: boolean; close: () => void;
  seen: Set<string>; markSeen: (id: string) => void; selected: string | null; setSelected: (id: string | null) => void;
};

export default function Rail({ p, mode, feed, openFrames, share, ask, open, close, seen, markSeen, selected, setSelected }: Props) {
  const [tab, setTab] = useState<"alerts" | "ask">("alerts");
  const select = (id: string) => { setSelected(id); markSeen(id); };
  useEffect(() => { if (selected) setTab("alerts"); }, [selected]); // a map pin can select too
  useEffect(() => { if (ask) setTab("ask"); }, [ask]); // "/" shortcut
  useEffect(() => { if (ask && tab === "ask") document.querySelector<HTMLInputElement>("[data-ask]")?.focus(); }, [ask, tab]);
  const count = useRef(p.order.length);
  useEffect(() => { // auto-open the newest alert when a HIGH one fires during playback (not on seeks or deep links)
    const newest = p.order[p.order.length - 1];
    if (p.playing && p.order.length > count.current && p.alerts[newest]?.severity === "HIGH") select(newest);
    if (p.order.length < count.current && selected && !p.alerts[selected]) setSelected(null); // rewound past it
    count.current = p.order.length;
  }, [p.order.length]); // only when the count changes
  const all = p.order.map((id) => p.alerts[id]);
  const sel = selected ? p.alerts[selected] : undefined;
  const openAlerts = all.filter((a) => a.status !== "resolved");
  const tabs = [["alerts", `Alerts (${openAlerts.length})`], ["ask", "Ask the analyst"]] as const;
  return (
    <aside hidden={!open} aria-label="Alerts and analyst"
      className="fixed inset-0 z-40 flex flex-col bg-bg md:static md:z-auto md:w-[400px] md:shrink-0 md:rounded-lg md:border md:border-line md:bg-surface">
      <div className="flex shrink-0 items-center border-b border-line px-2" role="tablist">
        {tabs.map(([t, label]) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-2.5 text-sm ${tab === t ? "border-primary font-semibold text-fg" : "border-transparent text-muted hover:text-fg"}`}>{label}</button>
        ))}
        <button onClick={close} aria-label="Close panel" className="ml-auto rounded p-1.5 text-muted hover:text-fg"><X {...ICON_BTN} aria-hidden /></button>
      </div>
      <div hidden={tab !== "alerts"} className="min-h-0 flex-1 overflow-y-auto p-3">
        {sel ? <AlertDetail key={sel.id} a={sel} history={p.history[sel.id] ?? []} ctx={p.context[sel.id]} mode={mode} feed={feed} seek={p.seekMs} back={() => setSelected(null)} openFrames={openFrames} link={share(sel.id)} />
          : <AlertList p={p} openFrames={openFrames} select={select} seen={seen} />}
        {!all.length && <Empty icon={ShieldCheck} title="No alerts yet" hint="Alerts appear here as rules fire during the replay." />}
      </div>
      <div hidden={tab !== "ask"} className="flex min-h-0 flex-1 flex-col"><Ask key={`${feed}-${mode}`} mode={mode} feed={feed} openFrames={openFrames} /></div>
    </aside>
  );
}

function AlertList({ p, openFrames, select, seen }: { p: Player; openFrames: OpenFrames; select: (id: string) => void; seen: Set<string> }) {
  const all = p.order.map((id) => p.alerts[id]);
  const open = all.filter((a) => a.status !== "resolved")
    .sort((a, b) => RANK[b.severity] - RANK[a.severity] || b.first_ts.localeCompare(a.first_ts));
  const resolved = all.filter((a) => a.status === "resolved");
  const card = (a: (typeof all)[number]) =>
    <AlertCard key={`${a.id}-${p.escalatedAt[a.id] ?? 0}`} a={a} escalated={a.id in p.escalatedAt} openFrames={openFrames}
      onOpen={() => select(a.id)} unread={!seen.has(a.id)} />;
  return (
    <div className="flex flex-col gap-2">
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
  );
}
