import { useState } from "react";
import { MessageSquare } from "lucide-react";
import { post } from "./api";
import type { Answer, Mode } from "./types";
import type { OpenFrames } from "./App";
import { Card, Chip, Empty, ErrorNote, ICON_BTN, Skeleton, SourceBadge, prettyText, useLoad } from "./ui";

type Turn = { q: string; a?: Answer; error?: string };

export default function Ask({ mode, openFrames }: { mode: Mode; openFrames: OpenFrames }) {
  const suggested = useLoad<string[]>("/suggested");
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const busy = turns.some((t) => !t.a && !t.error);

  async function ask(q: string) {
    if (!q.trim() || busy) return;
    setText("");
    setTurns((ts) => [{ q }, ...ts]);
    const done = (patch: Partial<Turn>) => setTurns((ts) => ts.map((t, i) => (i === 0 ? { ...t, ...patch } : t)));
    try { done({ a: await post<Answer>("/ask", { question: q, mode }) }); }
    catch (e) { done({ error: (e as Error).message }); }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {suggested.loading && <Skeleton rows={1} />}
        {suggested.error && <ErrorNote error={suggested.error} />}
        {suggested.data?.map((s) => <Chip key={s} onClick={() => ask(s)}>{s}</Chip>)}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="Ask about the day…" aria-label="Question"
          className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-fg" />
        <button disabled={busy || !text.trim()} className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-semibold text-on-primary disabled:opacity-50">
          <MessageSquare {...ICON_BTN} aria-hidden />Ask
        </button>
      </form>
      <Card title="Answers">
        <div className="flex flex-col divide-y divide-line">
          {!turns.length && <Empty icon={MessageSquare} title="No questions yet" hint="Pick a suggestion above or type your own question." />}
          {turns.map((t, i) => (
            <div key={turns.length - i} className="p-4">
              <p className="text-sm font-semibold text-fg">{t.q}</p>
              {!t.a && !t.error && <Skeleton rows={2} />}
              {t.error && <ErrorNote error={t.error} />}
              {t.a && (
                <>
                  <p className="mt-1 text-sm leading-relaxed text-fg">{prettyText(t.a.text)}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <SourceBadge source={t.a.source} model={t.a.llm_model} />
                    {t.a.cited_frame_ids.map((id) => (
                      <button key={id} onClick={() => openFrames([id], id)} title="Open in Explorer"
                        className="rounded border border-line px-1.5 font-mono text-[11px] text-primary hover:bg-surface-2">{id}</button>
                    ))}
                    {t.a.cited_frame_ids.length > 1 && (
                      <button onClick={() => openFrames(t.a!.cited_frame_ids, `Answer: ${t.q}`)} className="text-[11px] text-primary hover:underline">Open all in Explorer</button>
                    )}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
