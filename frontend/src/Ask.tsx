// "Ask the analyst" in the rail: a chat thread over POST /ask, citations open frames in the Explorer.
import { useEffect, useRef, useState } from "react";
import { MessageSquare, SendHorizontal } from "lucide-react";
import { post } from "./api";
import type { Answer, Feed, Mode } from "./types";
import type { OpenFrames } from "./App";
import { Chip, Empty, ErrorNote, ICON_BTN, SourceBadge, prettyText, useLoad } from "./ui";

type Turn = { q: string; a?: Answer; error?: string };

export default function Ask({ mode, feed, openFrames }: { mode: Mode; feed: Feed; openFrames: OpenFrames }) {
  const suggested = useLoad<string[]>("/suggested");
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const end = useRef<HTMLDivElement>(null);
  const busy = turns.some((t) => !t.a && !t.error);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns]);

  async function ask(q: string) {
    if (!q.trim() || busy) return;
    setText("");
    setTurns((ts) => [...ts, { q }]);
    const done = (patch: Partial<Turn>) => setTurns((ts) => ts.map((t, i) => (i === ts.length - 1 ? { ...t, ...patch } : t)));
    try { done({ a: await post<Answer>("/ask", { question: q, mode, feed }) }); }
    catch (e) { done({ error: (e as Error).message }); }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-3" aria-live="polite">
        {!turns.length && <Empty icon={MessageSquare} title="Ask about the day" hint="Answers come from the indexed frames and cite them. Try a suggestion below." />}
        <div className="flex flex-col gap-3">
          {turns.map((t, i) => (
            <div key={i} className="flex flex-col gap-2">
              <p className="ml-8 self-end rounded-lg bg-surface px-3 py-2 text-sm text-fg">{t.q}</p>
              {!t.a && !t.error && <p className="flex items-center gap-1 text-sm text-muted" role="status">Analyst is thinking<Dots /></p>}
              {t.error && <ErrorNote error={t.error} />}
              {t.a && (
                <div className="mr-8 flex flex-col gap-2 rounded-lg border border-line px-3 py-2">
                  <p className="text-sm leading-relaxed text-fg">{prettyText(t.a.text)}</p>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <SourceBadge source={t.a.source} model={t.a.llm_model} />
                    {t.a.cited_frame_ids.map((id) => (
                      <button key={id} onClick={() => openFrames([id], id)} title="Open in Explorer"
                        className="rounded border border-line px-1.5 font-mono text-[11px] text-primary-text hover:bg-surface">{id}</button>
                    ))}
                    {t.a.cited_frame_ids.length > 1 && (
                      <button onClick={() => openFrames(t.a!.cited_frame_ids, `Answer: ${t.q}`)} className="text-[11px] text-primary-text hover:underline">Open all</button>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
        <div ref={end} />
      </div>
      <div className="flex shrink-0 flex-col gap-2 border-t border-line p-3">
        {suggested.error && <ErrorNote error={suggested.error} />}
        <div className="flex flex-wrap gap-1.5">
          {suggested.data?.map((s) => <Chip key={s} onClick={() => ask(s)}>{s}</Chip>)}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="flex gap-2">
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="Ask about the day…" aria-label="Question" data-ask
            className="min-w-0 flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-fg" />
          <button disabled={busy || !text.trim()} aria-label="Ask"
            className="inline-flex items-center lift rounded-md bg-primary px-3 py-2 hover:bg-primary-hover text-on-primary disabled:opacity-50"><SendHorizontal {...ICON_BTN} aria-hidden /></button>
        </form>
      </div>
    </div>
  );
}

function Dots() {
  return <span className="inline-flex gap-0.5" aria-hidden>{[0, 150, 300].map((d) => <span key={d} className="h-1 w-1 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />)}</span>;
}
