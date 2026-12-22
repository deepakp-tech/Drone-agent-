// Logo mark: a top-down quadcopter inside a watch ring (same drawing as public/favicon.svg).
export default function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className="shrink-0">
      <rect width="32" height="32" rx="8" className="fill-raised stroke-line" />
      <circle cx="16" cy="16" r="11" fill="none" strokeWidth="1.5" strokeDasharray="3 2.5" className="stroke-muted" />
      <g strokeWidth="2" strokeLinecap="round" className="stroke-fg">
        <line x1="11" y1="11" x2="21" y2="21" /><line x1="11" y1="21" x2="21" y2="11" />
      </g>
      {[[10, 10], [22, 10], [10, 22], [22, 22]].map(([x, y]) => (
        <circle key={`${x}${y}`} cx={x} cy={y} r="3" strokeWidth="1.5" className="fill-raised stroke-fg" />
      ))}
      <rect x="13.5" y="13.5" width="5" height="5" rx="1.2" className="fill-ok" />
    </svg>
  );
}
