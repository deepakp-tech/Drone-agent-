// Altitude, battery and link over the day: three synced charts on one time axis. Bands and shaded windows come from
// the thresholds GET /telemetry returns (rules.yaml), never constants. Click a chart to seek the replay.
import { Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Reading, TelemetryData } from "./types";
import type { Player } from "./player";
import { hhmm, tok, useTheme } from "./ui";

const AXIS_W = 34, RIGHT = 8; // the plot area starts at AXIS_W in every chart, so a click maps to the same time
const ms = (iso: string) => new Date(iso).getTime();
const airborne = (r: Reading) => r.state === "patrolling" || r.state === "returning";
const clock = (t: number) => hhmm(new Date(t).toISOString());

/** [start, end] runs of consecutive readings where cond holds; a run ends at the first reading where it no longer does. */
function windows(rs: Reading[], cond: (r: Reading) => boolean): [number, number][] {
  const out: [number, number][] = [];
  let start: number | null = null;
  rs.forEach((r) => {
    if (cond(r)) start ??= ms(r.ts);
    else if (start !== null) { out.push([start, ms(r.ts)]); start = null; }
  });
  if (start !== null) out.push([start, ms(rs[rs.length - 1].ts)]);
  return out;
}

export default function TelemetryStrip({ p, tel }: { p: Player; tel: TelemetryData }) {
  useTheme(); // re-read tokens when the theme changes
  const { readings: rs, thresholds: th } = tel;
  if (!rs.length) return <p className="p-3 text-sm text-muted">No telemetry in this scenario.</p>;
  const data = rs.map((r) => ({ t: ms(r.ts), altitude: r.altitude, battery: r.battery, link: 0.5 })); // link: invisible series so the areas draw
  const domain = [data[0].t, data[data.length - 1].t];
  const now = p.now ? Math.min(Math.max(ms(p.now), domain[0]), domain[1]) : null;
  const gaps = data.slice(1).flatMap((d, i) => d.t - data[i].t > th.gap_s * 1000 ? [[data[i].t, d.t] as [number, number]] : []);
  const out = windows(rs, (r) => airborne(r) && (r.altitude < th.altitude_min_m || r.altitude > th.altitude_max_m));
  const low = windows(rs, (r) => airborne(r) && r.battery < th.battery_below);
  const seek = (e: React.MouseEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const f = (e.clientX - box.left - AXIS_W) / (box.width - AXIS_W - RIGHT);
    if (f >= 0 && f <= 1) p.seekMs(domain[0] + f * (domain[1] - domain[0]));
  };
  const axis = { stroke: tok("muted"), fontSize: 10, tickLine: false };
  const dash = { stroke: tok("muted"), strokeDasharray: "4 3", ifOverflow: "extendDomain" as const };
  const minW = (domain[1] - domain[0]) * 0.006; // a one-reading window is still visible
  const shade = (c: string, [a, b]: [number, number]) => <ReferenceArea key={`${c}${a}`} x1={a} x2={Math.max(b, a + minW)} fill={tok(c)} fillOpacity={0.25} ifOverflow="hidden" />;
  const cursor = now !== null && <ReferenceLine x={now} stroke={tok("primary")} strokeWidth={1.5} />;
  const chart = (h: number, kids: React.ReactNode, ticks = false) => (
    <ResponsiveContainer width="100%" height={h}>
      <LineChart data={data} syncId="telemetry" margin={{ top: 4, right: RIGHT, bottom: 0, left: 0 }}>
        <XAxis dataKey="t" type="number" domain={domain} hide={!ticks} tickFormatter={clock} {...axis} minTickGap={40} height={18} />
        {!ticks && <Tooltip labelFormatter={(t) => clock(Number(t))} formatter={(v, n) => [`${Math.round(Number(v))}${n === "battery" ? "%" : " m"}`, n === "battery" ? "Battery" : "Altitude"]}
          contentStyle={{ background: tok("surface"), border: `1px solid ${tok("line")}`, color: tok("fg"), fontSize: 12 }} cursor={{ stroke: tok("line") }} />}
        {kids}
        {cursor}
      </LineChart>
    </ResponsiveContainer>
  );
  const label = "pl-1 text-[11px] text-muted";
  return (
    <div className="cursor-crosshair select-none [&_*:focus]:outline-none" onClick={seek} title="Click to jump the replay to this time">
      <div className={label}>Altitude (m) · band {th.altitude_min_m}–{th.altitude_max_m} m</div>
      {chart(56, <>
        <YAxis width={AXIS_W} {...axis} tickCount={3} />
        {out.map((w) => shade("medium", w))}
        <ReferenceLine y={th.altitude_min_m} {...dash} /><ReferenceLine y={th.altitude_max_m} {...dash} />
        <Line dataKey="altitude" stroke={tok("primary")} dot={false} strokeWidth={1.5} isAnimationActive={false} />
      </>)}
      <div className={label}>Battery (%) · low below {th.battery_below}%</div>
      {chart(56, <>
        <YAxis width={AXIS_W} {...axis} domain={[0, 100]} ticks={[0, 50, 100]} />
        {low.map((w) => shade("high", w))}
        <ReferenceLine y={th.battery_below} {...dash} />
        <Line dataKey="battery" stroke={tok("ok")} dot={false} strokeWidth={1.5} isAnimationActive={false} />
      </>)}
      <div className={label}>Link · gaps over {th.gap_s / 60} min shaded {gaps.length ? `(${gaps.length})` : "(none)"}</div>
      {chart(42, <>
        <YAxis width={AXIS_W} domain={[0, 1]} tick={false} axisLine={false} />
        <ReferenceArea x1={domain[0]} x2={domain[1]} fill={tok("ok")} fillOpacity={0.08} />
        {gaps.map((w) => shade("high", w))}
        <Line dataKey="link" stroke="none" dot={false} activeDot={false} isAnimationActive={false} />
      </>, true)}
    </div>
  );
}
