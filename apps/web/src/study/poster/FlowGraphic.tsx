import { useId } from "react";
import type { Flow } from "./visuals";

function rows(v: Flow) {
  if (v.layout === "line") return v.nodes.map((n) => [n]);
  const remaining = new Set(v.nodes.map((n) => n.id));
  const levels: Flow["nodes"][] = [];
  while (remaining.size) {
    const level = v.nodes.filter(
      (n) => remaining.has(n.id) && !v.edges.some((e) => e.to === n.id && remaining.has(e.from)),
    );
    if (!level.length) return v.nodes.map((n) => [n]);
    levels.push(level);
    for (const n of level) remaining.delete(n.id);
  }
  return levels;
}
export function FlowGraphic({ v }: { v: Flow }) {
  const arrow = useId();
  const levels = rows(v);
  const cycle = v.layout === "cycle";
  const height = cycle ? Math.max(300, v.nodes.length * 56) : Math.max(260, levels.length * 94);
  const nodes = cycle
    ? v.nodes.map((n, i) => {
        const a = (2 * Math.PI * i) / v.nodes.length;
        return {
          ...n,
          x: 250 + 160 * Math.cos(a),
          y: height / 2 + (height / 2 - 36) * Math.sin(a),
          w: 148,
        };
      })
    : levels.flatMap((level, j) =>
        level.map((n, i) => ({
          ...n,
          x: (500 * (i + 0.5)) / level.length,
          y: (height * (j + 0.5)) / levels.length,
          w: Math.min(250, 480 / level.length - 10),
        })),
      );
  return (
    <svg viewBox={`0 0 500 ${height}`}>
      <defs>
        <marker
          id={arrow}
          refX="8"
          refY="5"
          markerWidth="5"
          markerHeight="5"
          viewBox="0 0 10 10"
          orient="auto-start-reverse"
        >
          <path d="M0 0L10 5 0 10Z" fill="currentColor" />
        </marker>
      </defs>
      {v.edges.map((e, i) => {
        const a = nodes.find((n) => n.id === e.from),
          b = nodes.find((n) => n.id === e.to);
        if (!a || !b) return null;
        const dx = b.x - a.x,
          dy = b.y - a.y;
        const cut = Math.min((b.w / 2 + 6) / Math.abs(dx), 32 / Math.abs(dy));
        const loop = a === b;
        return (
          <g key={i}>
            <path
              d={
                loop
                  ? `M${a.x} ${a.y} q${a.w} -60 ${a.w / 2 + 5} 0`
                  : `M${a.x} ${a.y}L${b.x - cut * dx} ${b.y - cut * dy}`
              }
              fill="none"
              stroke="currentColor"
              strokeWidth="4"
              markerEnd={`url(#${arrow})`}
            />
            {e.label && (
              <text
                x={(a.x + b.x) / 2}
                y={(a.y + b.y) / 2 + 5}
                fontSize="15"
                textAnchor="middle"
                fill="currentColor"
                stroke="var(--paper)"
                strokeWidth="5"
                paintOrder="stroke"
              >
                {e.label}
              </text>
            )}
          </g>
        );
      })}
      {nodes.map((n) => (
        <g key={n.id} transform={`translate(${n.x - n.w / 2} ${n.y - 27})`}>
          <rect
            width={n.w}
            height="54"
            rx="14"
            fill="var(--area,var(--gold))"
            stroke="currentColor"
            strokeWidth="3"
          />
          <foreignObject width={n.w} height="54">
            <div
              className="node-label"
              style={{ fontSize: Math.min(20, Math.sqrt((100 * n.w) / n.label.length)) }}
            >
              {n.label}
            </div>
          </foreignObject>
        </g>
      ))}
    </svg>
  );
}
