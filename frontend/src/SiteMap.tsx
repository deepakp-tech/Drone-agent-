// Top-down site map: zones, the drone (state color, battery ring), recent objects, alert glow, unobserved zones.
import type { Alert, Telemetry } from "./types";
import type { Player } from "./player";
import { RANK, pretty } from "./ui";

type Box = { x: number; y: number; w: number; h: number; label: string; restricted?: boolean };
const ZONES: Record<string, Box> = {
  main_gate: { x: 16, y: 16, w: 180, h: 150, label: "Main gate" },
  garage: { x: 222, y: 16, w: 180, h: 150, label: "Garage" },
  warehouse_back: { x: 428, y: 16, w: 196, h: 228, label: "Warehouse back", restricted: true },
  dock: { x: 222, y: 184, w: 180, h: 60, label: "Dock" },
};
const UNOBSERVED_MIN = 15;
const RECENT_MIN = 30; // objects seen in the last 30 sim minutes are drawn in their latest zone
const min = (a: string, b: string) => (new Date(a).getTime() - new Date(b).getTime()) / 60000;

type Tone = "ok" | "medium" | "low" | "high";
// Literal class names so Tailwind generates them.
const STROKE: Record<Tone, string> = { ok: "stroke-ok", medium: "stroke-medium", low: "stroke-low", high: "stroke-high" };
const FILL: Record<Tone, string> = { ok: "fill-ok", medium: "fill-medium", low: "fill-low", high: "fill-high" };
const DRONE_TONE: Record<Telemetry["state"], Tone> = { patrolling: "ok", returning: "medium", docked: "low", charging: "low" };
const battTone = (b: number): Tone => (b < 20 ? "high" : b < 50 ? "medium" : "ok");

type Props = { p: Player; selected?: Alert; zone: string | null; setZone: (z: string | null) => void };

export default function SiteMap({ p, selected, zone, setZone }: Props) {
  const t = p.telemetry;
  const glow: Record<string, Alert["severity"]> = {};
  for (const id of p.order) {
    const a = p.alerts[id];
    if (a.zone && a.status !== "resolved" && a.severity !== "LOW" && (!glow[a.zone] || RANK[a.severity] > RANK[glow[a.zone]])) glow[a.zone] = a.severity;
  }
  const latest = new Map<string, { zone: string; sig: string; ts: string }>();
  for (const { ev } of p.log) {
    if (ev.kind === "log" && ev.payload.entity_id && ev.payload.zone) latest.set(ev.payload.entity_id, { zone: ev.payload.zone, sig: ev.payload.signature ?? "", ts: ev.ts });
  }
  const objects = [...latest].filter(([, o]) => p.now && min(p.now, o.ts) <= RECENT_MIN);
  const droneZone = t && (t.state === "docked" || t.state === "charging" ? "dock" : t.zone);
  const d = droneZone ? ZONES[droneZone] : undefined;

  return (
    <svg viewBox="0 0 640 260" className="h-auto w-full md:h-[240px]" role="group" aria-label="Site map">
      <defs>
        <pattern id="hatch" patternUnits="userSpaceOnUse" width="8" height="8" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="8" className="stroke-medium/30" strokeWidth="3" />
        </pattern>
      </defs>
      {Object.entries(ZONES).map(([id, z]) => {
        const sev = glow[id];
        const seen = p.zoneSeen[id];
        const gap = p.now && id !== "dock" ? (seen ? Math.round(min(p.now, seen)) : null) : 0;
        const unobserved = p.now && id !== "dock" && (gap === null || gap > UNOBSERVED_MIN);
        const isSel = selected?.zone === id, active = zone === id;
        return (
          <g key={id} role="button" tabIndex={0} aria-pressed={active} aria-label={`${z.label}: filter the log`} className="cursor-pointer outline-none"
            onClick={() => setZone(active ? null : id)} onKeyDown={(e) => e.key === "Enter" && setZone(active ? null : id)}>
            <rect x={z.x} y={z.y} width={z.w} height={z.h} rx="8" className={active ? "fill-primary/12" : "fill-raised"} />
            {z.restricted && <rect x={z.x} y={z.y} width={z.w} height={z.h} rx="8" fill="url(#hatch)" />}
            <rect x={z.x} y={z.y} width={z.w} height={z.h} rx="8" fill="none" strokeWidth={sev || isSel || active ? 2.5 : 1}
              className={`${sev ? `${STROKE[sev === "HIGH" ? "high" : "medium"]} zone-glow` : isSel ? "stroke-fg" : active ? "stroke-primary" : "stroke-line"}`}
              strokeDasharray={isSel && !sev ? "6 4" : undefined} style={sev ? { color: `var(--${sev.toLowerCase()})` } : undefined} />
            <text x={z.x + 10} y={z.y + 22} className="fill-fg text-[15px] font-semibold">{z.label}</text>
            {z.restricted && <text x={z.x + 10} y={z.y + 36} className="fill-muted text-[12px]">Restricted</text>}
            {unobserved && (
              <g>
                <circle cx={z.x + 14} cy={z.y + (z.restricted ? 48 : 32)} r="3.5" className="fill-medium" />
                <text x={z.x + 22} y={z.y + (z.restricted ? 52 : 36)} className="fill-muted text-[12px]">{gap === null ? "Unobserved" : `Unobserved ${gap}m`}</text>
              </g>
            )}
            {objects.filter(([, o]) => o.zone === id).slice(0, 6).map(([eid, o], i) => (
              <g key={eid} transform={`translate(${z.x + 22 + i * 28}, ${z.y + z.h - 22})`}><title>{pretty(eid)}</title><Glyph sig={o.sig} /></g>
            ))}
          </g>
        );
      })}
      {t && d && (
        <g style={{ transform: `translate(${d.x + d.w / 2}px, ${d.y + d.h / 2 - (droneZone === "dock" ? 0 : 8)}px)`, transition: "transform 900ms ease-in-out" }}
          aria-label={`Drone: ${t.state}, battery ${Math.round(t.battery)}%`} role="img">
          <title>{`Drone ${t.state}, battery ${Math.round(t.battery)}%`}</title>
          <Quad tone={DRONE_TONE[t.state]} battery={t.battery} />
        </g>
      )}
    </svg>
  );
}

/** Top-down quadcopter: four rotors on X arms, body, heading notch, battery ring. */
function Quad({ tone, battery }: { tone: Tone; battery: number }) {
  const r = 22, c = 2 * Math.PI * r;
  return (
    <g>
      <circle r={r} fill="none" strokeWidth="3" className="stroke-line" />
      <circle r={r} fill="none" strokeWidth="3" strokeLinecap="round" className={STROKE[battTone(battery)]}
        strokeDasharray={`${(c * battery) / 100} ${c}`} transform="rotate(-90)" />
      <g className={STROKE[tone]} strokeWidth="2.5" strokeLinecap="round">
        <line x1="-10" y1="-10" x2="10" y2="10" /><line x1="-10" y1="10" x2="10" y2="-10" />
      </g>
      {[[-11, -11], [11, -11], [-11, 11], [11, 11]].map(([x, y]) => (
        <circle key={`${x}${y}`} cx={x} cy={y} r="5.5" className={`fill-surface ${STROKE[tone]}`} strokeWidth="2" />
      ))}
      <rect x="-4.5" y="-4.5" width="9" height="9" rx="2" className={FILL[tone]} />
      <path d="M0 -9 L3 -5 L-3 -5 Z" className={FILL[tone]} />
    </g>
  );
}

/** Person, truck, van or car, ~20px, centred on 0,0. */
function Glyph({ sig }: { sig: string }) {
  const [type, subtype] = sig.split(":");
  const cls = "fill-fg";
  if (type === "person") return <g className={cls}><circle cx="0" cy="-6" r="4" /><path d="M-6 9 Q-6 -1 0 -1 Q6 -1 6 9 Z" /></g>;
  if (subtype === "truck") return <g className={cls}><rect x="-11" y="-5" width="13" height="9" rx="1" /><path d="M3 -2 H8 L11 2 V4 H3 Z" /><circle cx="-6" cy="6" r="2.5" /><circle cx="6" cy="6" r="2.5" /></g>;
  if (subtype === "van") return <g className={cls}><path d="M-11 4 V-6 Q-11 -8 -9 -8 H5 L11 -1 V4 Z" /><circle cx="-6" cy="6" r="2.5" /><circle cx="6" cy="6" r="2.5" /></g>;
  return <g className={cls}><path d="M-11 4 V0 L-7 -5 H6 L11 0 V4 Z" /><circle cx="-6" cy="6" r="2.5" /><circle cx="6" cy="6" r="2.5" /></g>;
}
