// Clip feed: the real video, held to the replay clock, with the AI caption of the current frame below it.
import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import type { Captions } from "./types";
import type { Player } from "./player";
import { Badge, Card, ErrorNote, Skeleton, useLoad } from "./ui";

const ms = (iso: string) => new Date(iso).getTime();
/** Frame cNNN is clip second NNN, extracted as frames/(NNN+1).jpg. */
export const clipThumb = (frameId: string) => `/clip/frames/${String(Number(frameId.slice(1)) + 1).padStart(3, "0")}.jpg`;

export default function VideoPanel({ p }: { p: Player }) {
  const caps = useLoad<Captions>("/clip/captions.json");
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
  return (
    <Card title="Video" className="shrink-0" right={<span className="hidden text-[11px] text-muted sm:inline">Real clip · plays with the replay</span>}>
      <div className="flex flex-col gap-2 p-2">
        <video ref={video} src="/clip/clip.mp4" muted playsInline preload="auto" aria-label="Drone clip, warehouse back"
          onTimeUpdate={(e) => setSec(e.currentTarget.currentTime)} onSeeked={(e) => setSec(e.currentTarget.currentTime)}
          className="aspect-video max-h-[42vh] w-full rounded-md bg-black object-contain" />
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
