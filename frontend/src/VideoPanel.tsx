// Clip feed: the real video, held to the replay clock, with the AI caption of the current frame below it.
import { useEffect, useRef, useState } from "react";
import { ScanSearch, Sparkles } from "lucide-react";
import type { Captions, ClipOverlay, TrackedBox, Tracks } from "./types";
import type { Player } from "./player";
import { Badge, Card, ErrorNote, ICON_BTN, Skeleton, useLoad } from "./ui";

const ms = (iso: string) => new Date(iso).getTime();
/** Frame cNNN is clip second NNN, extracted as frames/(NNN+1).jpg. */
const CLASS: Record<string, string> = { // border + chip fill per class; fill tokens, chip text is text-on-fill (both themes)
  person: "border-high-fill bg-high-fill", truck: "border-medium-fill bg-medium-fill", car: "border-accent bg-accent", van: "border-accent bg-accent",
  forklift: "border-ok-fill bg-ok-fill", other: "border-low-fill bg-low-fill",
};
export const boxesNote = (model?: string) => `Boxes estimated by ${model ?? "a vision LLM"} (vision LLM), not a trained detector; ids from a simple IoU tracker.`;
export const clipThumb = (frameId: string) => `/clip/frames/${String(Number(frameId.slice(1)) + 1).padStart(3, "0")}.jpg`;

export default function VideoPanel({ p }: { p: Player }) {
  const caps = useLoad<Captions>("/clip/captions.json");
  const tracks = useLoad<Tracks>("/clip/tracks.json");
  const zone = useLoad<ClipOverlay>("/clip/overlay.json");
  const [overlay, setOverlay] = useState(true);
  const video = useRef<HTMLVideoElement>(null);
  const [sec, setSec] = useState(0);
  const first = p.evs.find((e) => e.kind !== "telemetry"), start = first ? ms(first.ts) : 0;
  const target = p.now && start ? Math.max(0, (ms(p.now) - start) / 1000) : 0; // replay clock as clip seconds
  useEffect(() => { // events land once a second; the video plays between them, re-synced only when it drifts
    const v = video.current;
    if (!v) return;
    v.playbackRate = Math.min(p.speed, 16);
    if (p.playing && !p.done) {
      if (Math.abs(v.currentTime - target) > 1.5) v.currentTime = target;
      if (v.paused) v.play().catch(() => {}); // autoplay may be refused until a click; the replay goes on
    } else {
      v.pause();
      v.currentTime = target;
    }
  }, [target, p.playing, p.done, p.speed]);
  const cap = caps.data?.frames.filter((c) => c.t <= sec + 0.25).at(-1);
  const boxes = tracks.data?.frames.filter((f) => f.t <= sec + 0.25).at(-1)?.objects ?? [];
  return (
    <Card title="Video" className="shrink-0" right={
      <span className="flex items-center gap-2">
        <span className="hidden text-[11px] text-muted sm:inline">Real clip · plays with the replay</span>
        <button onClick={() => setOverlay((o) => !o)} aria-pressed={overlay} title={boxesNote(tracks.data?.model)}
          className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs ${overlay ? "border-primary text-fg" : "border-line text-muted hover:text-fg"}`}>
          <ScanSearch {...ICON_BTN} aria-hidden />Overlay
        </button>
      </span>}>
      <div className="flex flex-col gap-2 p-2">
        <div title={overlay ? boxesNote(tracks.data?.model) : undefined} className="relative mx-auto aspect-video overflow-hidden rounded-md bg-black" style={{ width: "min(100%, calc(42vh * 16 / 9))" }}>
          <video ref={video} src="/clip/clip.mp4" muted playsInline preload="auto" aria-label="Drone clip, warehouse back"
            onTimeUpdate={(e) => setSec(e.currentTarget.currentTime)} onSeeked={(e) => setSec(e.currentTarget.currentTime)}
            className="h-full w-full object-contain" />
          {overlay && <Overlay boxes={boxes} zone={zone.data} />}
        </div>
        {caps.loading ? <Skeleton rows={1} /> : caps.error ? <ErrorNote error={caps.error} /> : (
          <p className="flex items-start gap-2 px-1 text-sm text-fg" aria-live="polite">
            <Badge tone="ai" icon={Sparkles} title={`Generated offline by ${cap?.model ?? caps.data?.model}`}>AI caption</Badge>
            <span className="font-mono text-xs leading-5 text-muted">{Math.floor(sec)}s</span>
            <span className="flex-1">{cap?.caption ?? "—"}</span>
          </p>
        )}
      </div>
    </Card>
  );
}

/** Boxes are [ymin, xmin, ymax, xmax] in 0-1000 of the frame, so percentages place them on the video at any size. */
function Overlay({ boxes, zone }: { boxes: TrackedBox[]; zone?: ClipOverlay }) {
  const pct = (v: number) => `${v / 10}%`;
  return (
    <div className="pointer-events-none absolute inset-0">
      {zone && <>
        <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" className="absolute inset-0 h-full w-full" aria-hidden>
          <polygon points={zone.polygon.map((p) => p.join(",")).join(" ")} className="fill-high-fill/12 stroke-high-fill"
            strokeWidth={2} strokeDasharray="8 6" vectorEffect="non-scaling-stroke" />
        </svg>
        <span className="absolute bottom-1 left-1 rounded bg-high-fill px-1.5 py-px text-[11px] font-semibold text-on-fill">{zone.label}</span>
      </>}
      {boxes.map((b) => {
        const [y0, x0, y1, x1] = b.box, cls = CLASS[b.label] ?? CLASS.other;
        return (
          <div key={b.track_id} className={`absolute border-2 ${cls.split(" ")[0]}`}
            style={{ top: pct(y0), left: pct(x0), width: pct(x1 - x0), height: pct(y1 - y0) }}>
            <span className={`absolute left-0 ${y0 < 60 ? "top-0" : "-top-5"} rounded-sm px-1 font-mono text-[10px] leading-4 whitespace-nowrap text-on-fill ${cls.split(" ")[1]}`}>
              {b.label} {b.confidence.toFixed(2)} · {b.track_id}
            </span>
          </div>
        );
      })}
    </div>
  );
}
