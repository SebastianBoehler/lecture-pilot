import { useEffect, useId, useRef, useState } from "react";
import type { Geometry } from "./compute";
import { formatValue, linear, type Scale } from "./scale";

const M = { top: 18, right: 18, bottom: 40, left: 50 };
type Props = {
  layers: { g: Geometry; tone: number }[];
  x: [number, number];
  y: [number, number];
  xLabel: string;
  yLabel: string;
  label: string;
  locale: string;
};

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(560);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.round(entry.contentRect.width);
      if (next > 0) setWidth(next);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

const r = (v: number) => Math.round(v * 100) / 100;
function path(points: [number, number][], xs: Scale, ys: Scale): string {
  let d = "";
  let open = false;
  for (const [x, y] of points) {
    if (!Number.isFinite(y)) {
      open = false;
      continue;
    }
    d += `${open ? "L" : "M"}${r(xs(x))},${r(ys(y))}`;
    open = true;
  }
  return d;
}

type XScale = Scale & { range1: number };
function Layer({
  g,
  tone,
  xs,
  ys,
  height,
}: {
  g: Geometry;
  tone: number;
  xs: XScale;
  ys: Scale;
  height: number;
}) {
  const stroke = `ex-stroke-${tone}`;
  const fill = `ex-fill-${tone}`;
  switch (g.kind) {
    case "curve":
      return <path d={path(g.points, xs, ys)} className={`ex-line ${stroke}`} />;
    case "area": {
      const finite = g.points.filter((p) => Number.isFinite(p[1]));
      if (finite.length < 2) return null;
      const d = `${path(finite, xs, ys)}L${r(xs(finite[finite.length - 1][0]))},${r(ys(0))}L${r(xs(finite[0][0]))},${r(ys(0))}Z`;
      return <path d={d} className={`${fill} ex-wash-strong`} />;
    }
    case "stems":
      return (
        <g>
          {g.points.map(([x, y]) => {
            if (!Number.isFinite(y)) return null;
            const on = !g.range || (x >= g.range[0] && x <= g.range[1]);
            const cls = on ? `${stroke} ${fill}` : "ex-stroke-muted ex-fill-muted";
            return (
              <g key={x} className={cls} opacity={on ? 1 : 0.45}>
                <line x1={r(xs(x))} x2={r(xs(x))} y1={r(ys(0))} y2={r(ys(y))} strokeWidth={2} />
                <circle cx={r(xs(x))} cy={r(ys(y))} r={3.2} className="ex-dot" />
              </g>
            );
          })}
        </g>
      );
    case "samples":
      return (
        <g className={fill}>
          {g.bins.map((b) => (
            <rect
              key={b.x0}
              x={r(xs(b.x0)) + 0.5}
              width={Math.max(0, r(xs(b.x1) - xs(b.x0)) - 1)}
              y={r(ys(b.density))}
              height={Math.max(0, r(ys(0) - ys(b.density)))}
              className="ex-wash"
            />
          ))}
        </g>
      );
    case "series":
      return (
        <g>
          <path d={path(g.points, xs, ys)} className={`ex-line ex-thin ${stroke}`} />
          {g.batches.map((b) => (
            <line
              key={b.x0}
              x1={r(xs(b.x0))}
              x2={r(xs(b.x1))}
              y1={r(ys(b.mean))}
              y2={r(ys(b.mean))}
              className="ex-batch ex-stroke-2"
            />
          ))}
        </g>
      );
    case "intervals":
      return (
        <g>
          {g.rows.map((row) => (
            <g
              key={row.x}
              className={row.covers === false ? "ex-stroke-2 ex-fill-2" : `${stroke} ${fill}`}
            >
              <line
                x1={r(xs(row.x))}
                x2={r(xs(row.x))}
                y1={r(ys(row.lo))}
                y2={r(ys(row.hi))}
                strokeWidth={row.covers === false ? 2.5 : 1.5}
              />
              <circle cx={r(xs(row.x))} cy={r(ys(row.mean))} r={2} />
            </g>
          ))}
          {g.truth !== null && (
            <line
              x1={0}
              x2={r(xs.range1)}
              y1={r(ys(g.truth))}
              y2={r(ys(g.truth))}
              className="ex-rule"
            />
          )}
        </g>
      );
    case "level":
      return Number.isFinite(g.y) ? (
        <line x1={0} x2={r(xs.range1)} y1={r(ys(g.y))} y2={r(ys(g.y))} className="ex-rule" />
      ) : null;
    case "marker":
      return Number.isFinite(g.x) ? (
        <line x1={r(xs(g.x))} x2={r(xs(g.x))} y1={0} y2={height} className="ex-rule" />
      ) : null;
  }
}

/** Marker and level labels, outside the clip and kept inside the plot's width. */
type LabelProps = {
  g: Geometry;
  row: number;
  xs: XScale;
  ys: Scale;
  height: number;
  locale: string;
};
function Label({ g, row, xs, ys, height, locale }: LabelProps) {
  const w = xs.range1;
  if (g.kind === "level" && Number.isFinite(g.y) && ys(g.y) >= 0 && ys(g.y) <= height) {
    return (
      <text x={w - 4} y={r(ys(g.y)) - 5} textAnchor="end" className="ex-text-strong ex-halo">
        {g.label}
      </text>
    );
  }
  if (g.kind !== "marker" || !Number.isFinite(g.x) || xs(g.x) < 0 || xs(g.x) > w) return null;
  const at = xs(g.x);
  const anchor = at < w * 0.25 ? "start" : at > w * 0.75 ? "end" : "middle";
  const shift = anchor === "start" ? 4 : anchor === "end" ? -4 : 0;
  return (
    <text
      x={r(at + shift)}
      y={row % 2 ? 12 : -5}
      textAnchor={anchor}
      className="ex-text-strong ex-halo"
    >
      {g.label} = {formatValue(g.x, locale)}
    </text>
  );
}

export default function ExplainerPlot({ layers, x, y, xLabel, yLabel, label, locale }: Props) {
  const [ref, width] = useWidth();
  const clip = `ex-clip-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const height = width < 440 ? 220 : 280;
  const w = Math.max(40, width - M.left - M.right);
  const h = height - M.top - M.bottom;
  const xs = Object.assign(linear(x, [0, w]), { range1: w });
  const ys = linear(y, [h, 0]);
  const order = ["area", "samples", "intervals", "series", "stems", "curve", "level", "marker"];
  const sorted = [...layers].sort((a, b) => order.indexOf(a.g.kind) - order.indexOf(b.g.kind));
  return (
    <div ref={ref} className="ex-plot">
      <svg width={width} height={height} role="img" aria-label={label}>
        <defs>
          <clipPath id={clip}>
            <rect x={0} y={-M.top} width={w} height={h + M.top} />
          </clipPath>
        </defs>
        <g transform={`translate(${M.left},${M.top})`}>
          {ys.ticks(5).map((t) => (
            <g key={t} transform={`translate(0,${r(ys(t))})`} aria-hidden="true">
              <line x2={w} className="ex-grid" />
              <text x={-8} dy="0.32em" textAnchor="end" className="ex-text">
                {formatValue(t, locale)}
              </text>
            </g>
          ))}
          {xs.ticks(w < 320 ? 4 : 7).map((t) => (
            <g key={t} transform={`translate(${r(xs(t))},${h})`} aria-hidden="true">
              <line y2={4} className="ex-axis" />
              <text y={17} textAnchor="middle" className="ex-text">
                {formatValue(t, locale)}
              </text>
            </g>
          ))}
          <line x2={w} y1={h} y2={h} className="ex-axis" />
          {y[0] < 0 && y[1] > 0 && <line x2={w} y1={r(ys(0))} y2={r(ys(0))} className="ex-axis" />}
          <text x={w / 2} y={h + 34} textAnchor="middle" className="ex-text ex-axis-title">
            {xLabel}
          </text>
          <text
            transform={`translate(${-38},${h / 2}) rotate(-90)`}
            textAnchor="middle"
            className="ex-text ex-axis-title"
          >
            {yLabel}
          </text>
          <g clipPath={`url(#${clip})`}>
            {sorted.map(({ g, tone }, i) => (
              <Layer key={i} g={g} tone={tone} xs={xs} ys={ys} height={h} />
            ))}
          </g>
          {layers
            .filter((l) => l.g.kind === "marker" || l.g.kind === "level")
            .map(({ g }, i) => (
              <Label key={i} g={g} row={i} xs={xs} ys={ys} height={h} locale={locale} />
            ))}
        </g>
      </svg>
    </div>
  );
}
