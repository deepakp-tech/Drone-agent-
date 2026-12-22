import { useState } from "react";
import { post } from "./api";
import type { Answer, Mode } from "./types";
import { Badge, Card, Status, useLoad, type OpenFrames } from "./App";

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
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-2">
        <Status loading={suggested.loading} error={suggested.error} />
        {suggested.data?.map((s) => (
          <button key={s} onClick={() => ask(s)} disabled={busy}
            className="rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:border-cyan-500 hover:text-cyan-200 disabled:opacity-50">{s}</button>
        ))}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="Ask about the day…"
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm" />
        <button disabled={busy || !text.trim()} className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">Ask</button>
      </form>
      <Card title="Answers">
        <div className="flex flex-col divide-y divide-slate-800">
          <Status empty={!turns.length} emptyText="Ask a question or pick a suggestion." />
          {turns.map((t, i) => (
            <div key={turns.length - i} className="p-4">
              <p className="text-sm font-semibold text-slate-200">Q: {t.q}</p>
              {!t.a && !t.error && <p className="mt-1 text-sm text-slate-500">Thinking…</p>}
              {t.error && <p className="mt-1 text-sm text-red-400">Error: {t.error}</p>}
              {t.a && (
                <>
                  <p className="mt-1 text-sm text-slate-300">{t.a.text}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <Badge tone={t.a.source === "llm" ? "violet" : "slate"}>{t.a.llm_model ?? t.a.source}</Badge>
                    {t.a.cited_frame_ids.map((id) => (
                      <button key={id} onClick={() => openFrames([id], id)}
                        className="rounded border border-cyan-800 px-1.5 font-mono text-[11px] text-cyan-300 hover:bg-cyan-900/40">{id}</button>
                    ))}
                    {t.a.cited_frame_ids.length > 1 && (
                      <button onClick={() => openFrames(t.a!.cited_frame_ids, `answer: ${t.q}`)} className="text-[11px] text-cyan-400 underline">open all</button>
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
