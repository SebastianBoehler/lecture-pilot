import { useId } from "react";
import { evaluate, isPlotNode } from "../plotTree";
import type { Curve } from "./visuals";
function sample(v: Curve) {
  if (v.type === "steps") return v.points;
  if (!isPlotNode(v.tree)) return [];
  return Array.from({ length: 401 }, (_, i) => {
    const x = v.x_min + ((v.x_max - v.x_min) * i) / 400;
    const y = evaluate(v.tree, x, v.parameters);
    return { x, y: Math.abs(y) <= 1e6 ? y : NaN };
  });
}

export function CurveGraphic({ v }: { v: Curve }) {
  const pattern = useId();
  const pts = sample(v);
  const ys = pts.map((p) => p.y).filter(Number.isFinite);
  if (ys.length < 2) return null;
  const lo = Math.min(...ys, 0),
    hi = Math.max(...ys, 0);
  const start = pts[0].x,
    end = pts[pts.length - 1].x;
  const x = (value: number) =>
    26 + ((value - start) / (end - start)) * (v.type === "steps" ? 386 : 440);
  const y = (value: number) => 231 - ((value - lo) / (hi - lo || 1)) * 190;
  const base = y(0);
  const path = pts
    .map((p, i) => {
      if (!Number.isFinite(p.y)) return "";
      return (Number.isFinite(pts[i - 1]?.y) ? "L" : "M") + x(p.x) + " " + y(p.y);
    })
    .join(" ");
  return (
    <>
      <defs>
        <pattern id={pattern} width="6" height="6" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1" opacity=".34" fill="var(--ink)" />
        </pattern>
      </defs>
      <path
        d={`M18 238 V16 m-7 11 7 -11 7 11 M17 ${base} H479 l-11 -7 m0 14 11 -7`}
        stroke="currentColor"
        strokeWidth="3"
        fill="none"
      />
      <g fontSize="24" fontFamily="var(--math)" fontStyle="italic" fill="currentColor">
        <text x="36" y="24">
          {v.y_label}
        </text>
        <text x="476" textAnchor="end" y="266">
          {v.x_label}
        </text>
      </g>
      {v.type === "function_plot" ? (
        <>
          <path d={path} fill="none" stroke="var(--area,var(--gold))" strokeWidth="13" />
          <path d={path} fill="none" stroke="currentColor" strokeWidth="5" />
        </>
      ) : (
        pts.map((p, i) => {
          const left = x(p.x),
            top = y(p.y),
            right = i + 1 < pts.length ? x(pts[i + 1].x) : 466;
          return (
            <g key={i}>
              <rect
                x={left}
                y={Math.min(top, base)}
                width={right - left}
                height={Math.abs(base - top)}
                fill="var(--area,var(--gold))"
                opacity={0.45 + (i * 0.55) / pts.length}
              />
              <rect
                x={left}
                y={Math.min(top, base)}
                width={right - left}
                height={Math.abs(base - top)}
                fill={`url(#${pattern})`}
              />
              <path d={`M${left} ${top}H${right}`} stroke="currentColor" strokeWidth="6" />
              <path
                d={`M${left} ${top} V${base}`}
                stroke="currentColor"
                strokeWidth="2"
                strokeDasharray="4 5"
              />
              <circle cx={left} cy={top} r="9" fill="currentColor" />
              {i > 0 && pts[i - 1].y !== p.y && (
                <circle
                  cx={left}
                  cy={y(pts[i - 1].y)}
                  r="8"
                  fill="var(--paper)"
                  stroke="currentColor"
                  strokeWidth="4"
                />
              )}
            </g>
          );
        })
      )}
    </>
  );
}
