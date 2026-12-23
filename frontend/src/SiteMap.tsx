// Site plan, north up, from zone positions in metres (GET /telemetry): zones, day route, drone (state color, battery ring),
// recent objects, numbered alert pins, alert glow, unobserved zones.
import type { Alert, Reading, Telemetry, TelemetryData } from "./types";
import type { Player } from "./player";
import { RANK, pretty } from "./ui";

const S = 1.5; // px per metre
const BW = 110, BH = 70; // zone area, px
const GRID_M = 25, SCALE_M = 50;
const UNOBSERVED_MIN = 15;
const RECENT_MIN = 30; // objects seen in the last 30 sim minutes are drawn in their latest zone
const ms = (iso: string) => new Date(iso).getTime();
const min = (a: string, b: string) => (ms(a) - ms(b)) / 60000;

type Tone = "ok" | "medium" | "low" | "high";
// Literal class names so Tailwind generates them.
const STROKE: Record<Tone, string> = { ok: "stroke-ok", medium: "stroke-medium", low: "stroke-low", high: "stroke-high" };
const FILL: Record<Tone, string> = { ok: "fill-ok", medium: "fill-medium", low: "fill-low", high: "fill-high" };
const DRONE_TONE: Record<Telemetry["state"], Tone> = { patrolling: "ok", returning: "medium", docked: "low", charging: "low" };
const battTone = (b: number): Tone => (b < 20 ? "high" : b < 50 ? "medium" : "ok");

type Props = {
  p: Player; tel: TelemetryData; selected?: Alert; zone: string | null; setZone: (z: string | null) => void;
  openAlert: (a: Alert) => void;
};

export default function SiteMap({ p, tel, selected, zone, setZone, openAlert }: Props) {
  const xy = ([x, y]: [number, number]) => [x * S, -y * S]; // SVG y grows down: north up
  const parked = (r: Reading) => r.state === "docked" || r.state === "charging";
  const at = (r: Reading) => xy(parked(r) ? tel.dock : tel.zones[r.zone].pos);
  const now = p.now ? ms(p.now) : -Infinity;
  const past = tel.readings.filter((r) => ms(r.ts) <= now);
  const route = dedupe(tel.readings.map(at)), done = dedupe(past.map(at));
  const head = past.length ? past[past.length - 1] : null;
  const [hx, hy] = head ? at(head) : [0, 0], off = head && !parked(head) ? [30, 10] : [0, 0]; // airborne: right of the zone label
  const patrolled: Record<string, string> = {};
  for (const r of past) if (r.state === "patrolling") patrolled[r.zone] = r.ts;

  const glow: Record<string, Alert["severity"]> = {};
  const pins: Record<string, { a: Alert; n: number }[]> = {};
  p.order.forEach((id, i) => {
    const a = p.alerts[id];
    if (!a.zone) return;
    (pins[a.zone] ??= []).push({ a, n: i + 1 });
    if (a.status !== "resolved" && a.severity !== "LOW" && (!glow[a.zone] || RANK[a.severity] > RANK[glow[a.zone]])) glow[a.zone] = a.severity;
  });
  const latest = new Map<string, { zone: string; sig: string; ts: string }>();
  for (const { ev } of p.log) {
    if (ev.kind === "log" && ev.payload.entity_id && ev.payload.zone) latest.set(ev.payload.entity_id, { zone: ev.payload.zone, sig: ev.payload.signature ?? "", ts: ev.ts });
  }
  const objects = [...latest].filter(([, o]) => p.now && min(p.now, o.ts) <= RECENT_MIN);

  // View box: every zone area and the dock, plus a margin and a row for the scale bar.
  const pts = [xy(tel.dock), ...Object.values(tel.zones).map((z) => xy(z.pos))];
  const x0 = Math.min(...pts.map(([x]) => x)) - BW / 2 - 12, x1 = Math.max(...pts.map(([x]) => x)) + BW / 2 + 12;
  const y0 = Math.min(...pts.map(([, y]) => y)) - BH / 2 - 14, y1 = Math.max(...pts.map(([, y]) => y)) + BH / 2 + 28;
  const grid = (a: number, b: number) => Array.from({ length: Math.floor((b - a) / (GRID_M * S)) + 1 }, (_, i) => Math.ceil(a / (GRID_M * S)) * GRID_M * S + i * GRID_M * S);
  const [dx, dy] = xy(tel.dock);

  return (
    <svg viewBox={`${x0} ${y0} ${x1 - x0} ${y1 - y0}`} className="h-auto w-full md:h-[280px]" role="group" aria-label="Site plan, north up">
      <defs>
        <pattern id="hatch" patternUnits="userSpaceOnUse" width="8" height="8" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="8" className="stroke-medium/30" strokeWidth="3" />
        </pattern>
      </defs>
      <g className="stroke-line/60" strokeWidth="0.5" aria-hidden>
        {grid(x0, x1).map((x) => <line key={`x${x}`} x1={x} x2={x} y1={y0} y2={y1} />)}
        {grid(y0, y1).map((y) => <line key={`y${y}`} y1={y} y2={y} x1={x0} x2={x1} />)}
      </g>
      <g transform={`translate(${x0 + 18}, ${y0 + 22})`} aria-label="North" role="img">
        <path d="M0 -12 L6 6 L0 2 L-6 6 Z" className="fill-muted" /><text y="20" textAnchor="middle" className="fill-muted text-[11px] font-semibold">N</text>
      </g>
      <g transform={`translate(${x1 - 12 - SCALE_M * S}, ${y1 - 12})`} className="fill-muted" aria-label={`Scale: ${SCALE_M} metres`} role="img">
        <path d={`M0 -4 V0 H${SCALE_M * S} V-4`} fill="none" className="stroke-muted" strokeWidth="1.5" />
        <text x={SCALE_M * S / 2} y="-7" textAnchor="middle" className="text-[10px]">{SCALE_M} m</text>
      </g>
      <polyline points={route.join(" ")} fill="none" className="stroke-line" strokeWidth="2" strokeLinejoin="round" />
      {done.length > 1 && <polyline points={done.join(" ")} fill="none" className="stroke-primary" strokeWidth="2.5" strokeLinejoin="round" />}
      <g transform={`translate(${dx}, ${dy})`} aria-label="Dock" role="img">
        <rect x="-14" y="-14" width="28" height="28" rx="6" className="fill-raised stroke-muted" strokeWidth="1.5" />
        <path d="M-5 -6 V6 M5 -6 V6 M-5 0 H5" className="stroke-muted" strokeWidth="2" strokeLinecap="round" />
        <text y="27" textAnchor="middle" className="fill-muted text-[11px]">Dock</text>
      </g>
      {Object.entries(tel.zones).map(([id, z]) => {
        const [cx, cy] = xy(z.pos), x = cx - BW / 2, y = cy - BH / 2;
        const sev = glow[id], seen = patrolled[id];
        const gap = p.now && seen ? Math.round(min(p.now, seen)) : null;
        const unobserved = !!p.now && (gap === null || gap > UNOBSERVED_MIN);
        const isSel = selected?.zone === id, active = zone === id;
        const lines = [z.restricted && "Restricted", unobserved && (gap === null ? "Unobserved" : `Unobserved ${gap}m`)].filter(Boolean) as string[];
        return (
          <g key={id}>
            <g role="button" tabIndex={0} aria-pressed={active} aria-label={`${pretty(id)}: filter the log`} className="cursor-pointer outline-none"
              onClick={() => setZone(active ? null : id)} onKeyDown={(e) => e.key === "Enter" && setZone(active ? null : id)}>
              <rect x={x} y={y} width={BW} height={BH} rx="8" className={active ? "fill-primary/12" : "fill-raised"} />
              {z.restricted && <rect x={x} y={y} width={BW} height={BH} rx="8" fill="url(#hatch)" />}
              <rect x={x} y={y} width={BW} height={BH} rx="8" fill="none" strokeWidth={sev || isSel || active ? 2.5 : 1}
                className={`${sev ? `${STROKE[sev.toLowerCase() as Tone]} zone-glow` : isSel ? "stroke-fg" : active ? "stroke-primary" : "stroke-line"}`}
                strokeDasharray={isSel && !sev ? "6 4" : undefined} style={sev ? { color: `var(--${sev.toLowerCase()})` } : undefined} />
              <text x={x + 8} y={y + 20} className="fill-fg text-[12px] font-semibold">{pretty(id)}</text>
              {lines.map((l, i) => (
                <text key={l} x={x + 8} y={y + 34 + i * 12} className={`text-[10px] ${l.startsWith("Unobs") ? "fill-medium" : "fill-muted"}`}>{l}</text>
              ))}
              {objects.filter(([, o]) => o.zone === id).slice(0, 4).map(([eid, o], i) => (
                <g key={eid} transform={`translate(${x + 18 + i * 26}, ${y + BH - 12}) scale(0.8)`}><title>{pretty(eid)}</title><Glyph sig={o.sig} /></g>
              ))}
            </g>
            {(pins[id] ?? []).slice(-5).map(({ a, n }, i) => {
              const off = a.status === "resolved";
              return (
                <g key={a.id} role="button" tabIndex={0} aria-label={`Alert ${n}: ${a.message}. Open and jump the replay there`}
                  transform={`translate(${x + BW - 10 - i * 19}, ${y})`} className="cursor-pointer outline-none"
                  onClick={() => openAlert(a)} onKeyDown={(e) => e.key === "Enter" && openAlert(a)}>
                  <title>{`#${n} ${a.message}${off ? " (resolved)" : ""}${a.entity_id ? "" : "\nDrone alert (shown at drone position)"}`}</title>
                  <circle r="8.5" strokeWidth={selected?.id === a.id ? 2 : 1.5} className={`${off ? "fill-raised stroke-line" : `${FILL[a.severity.toLowerCase() as Tone]} stroke-surface`} ${selected?.id === a.id ? "stroke-fg" : ""}`} />
                  <text y="3.5" textAnchor="middle" className={`text-[10px] font-bold ${off ? "fill-muted" : "fill-bg"}`}>{n}</text>
                </g>
              );
            })}
          </g>
        );
      })}
      {head && (
        <g style={{ transform: `translate(${hx + off[0]}px, ${hy + off[1]}px)`, transition: "transform 900ms ease-in-out" }}
          aria-label={`Drone: ${head.state}, battery ${Math.round(head.battery)}%`} role="img">
          <title>{`Drone ${head.state}, battery ${Math.round(head.battery)}%`}</title>
          <g transform="scale(0.75)"><Quad tone={DRONE_TONE[head.state]} battery={head.battery} /></g>
        </g>
      )}
    </svg>
  );
}

/** Drop consecutive repeats so the route only has a vertex where the drone changed place. */
function dedupe(pts: number[][]): string[] {
  return pts.filter((q, i) => i === 0 || q[0] !== pts[i - 1][0] || q[1] !== pts[i - 1][1]).map(([x, y]) => `${x},${y}`);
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
