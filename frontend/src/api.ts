/** Same-origin fetch helpers; FastAPI errors arrive as {detail}. */
async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `${r.status} ${r.statusText}`);
  }
  const body = await r.json();
  if (init?.method === "POST" && fellBack(body)) fallbackListeners.forEach((f) => f());
  return body;
}

/** A live call (POST) answered by a deterministic fallback means the LLM just failed (rate limit or error). */
type Src = { source?: string };
const fellBack = (b: Src & { detections?: Src[] }) => b.source === "fallback" || !!b.detections?.some((d) => d.source === "fallback");
const fallbackListeners = new Set<() => void>();
export const onFallback = (f: () => void) => { fallbackListeners.add(f); return () => { fallbackListeners.delete(f); }; };

export const get = <T,>(path: string) => req<T>(path);
export const post = <T,>(path: string, body: unknown) =>
  req<T>(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
