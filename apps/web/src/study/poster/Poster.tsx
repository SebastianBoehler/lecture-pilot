import { course, id } from "../api";
import { useJob } from "../query";
import { Text } from "../AnswerEditor";
import { CurveGraphic } from "./CurveGraphic";
import { FlowGraphic } from "./FlowGraphic";
import type { Visual } from "./visuals";

type Result =
  | { status: "generating" }
  | { concept_id: string; generated_at: string; caption: string; visual: Visual };

export default function Poster({ cid, concept }: { cid: string; concept: string }) {
  const { data, error } = useJob<Result>(
    course(cid) + "/posters/" + id(concept),
    (v) => "status" in v,
  );
  if (
    error ||
    !data ||
    !("visual" in data) ||
    data.concept_id !== concept ||
    !data.visual ||
    data.visual.type === "typographic"
  )
    return null;
  return (
    <figure role="img" aria-label={data.caption}>
      <Graphic v={data.visual} />
      <figcaption>{data.caption}</figcaption>
    </figure>
  );
}

function Graphic({ v }: { v: Visual }) {
  switch (v.type) {
    case "flow":
      return <FlowGraphic v={v} />;
    case "steps":
    case "function_plot":
      return (
        <svg viewBox="0 0 500 278">
          <CurveGraphic v={v} />
        </svg>
      );
    case "formula":
      return (
        <svg viewBox="0 0 500 180">
          <foreignObject width="500" height="180">
            <div className="poster-math">
              <Text text={"$$\n" + v.tex + "\n$$"} />
            </div>
          </foreignObject>
        </svg>
      );
    case "timeline":
      return (
        <svg viewBox={`0 0 500 ${v.events.length * 62}`}>
          <path d={`M164 31v${(v.events.length - 1) * 62}`} stroke="currentColor" strokeWidth="5" />
          {v.events.map((e, i) => (
            <g key={i} transform={`translate(0 ${i * 62})`}>
              <circle
                cx="164"
                cy="31"
                r="11"
                fill="var(--area,var(--gold))"
                stroke="currentColor"
                strokeWidth="4"
              />
              <foreignObject width="500" height="62">
                <div className="timeline-row">
                  <b>{e.when}</b>
                  <span>{e.label}</span>
                </div>
              </foreignObject>
            </g>
          ))}
        </svg>
      );
    case "bars": {
      const values = v.bars.map((b) => b.value),
        min = Math.min(0, ...values),
        max = Math.max(0, ...values);
      const x = (n: number) => 180 + (245 * (n - min)) / (max - min || 1);
      return (
        <svg viewBox={`0 0 500 ${v.bars.length * 48}`}>
          {v.bars.map(({ label, value }, i) => (
            <g key={i} transform={`translate(0 ${i * 48})`}>
              <foreignObject width="172" height="48">
                <div className="bar-label">{label}</div>
              </foreignObject>
              <rect
                x={x(Math.min(0, value))}
                y="6"
                width={Math.abs(x(value) - x(0))}
                height="36"
                rx="4"
                fill="var(--area,var(--gold))"
                stroke="currentColor"
                strokeWidth="3"
              />
              <text
                x="497"
                y="31"
                fill="currentColor"
                textAnchor="end"
                fontSize={Math.min(18, 106 / String(value).length)}
                fontWeight="bold"
              >
                {value}
              </text>
            </g>
          ))}
          {v.cumulative && (
            <polyline
              points={values.map((n, i) => x(n) + "," + (48 * i + 24)).join(" ")}
              fill="none"
              stroke="currentColor"
              strokeWidth="4"
            />
          )}
        </svg>
      );
    }
  }
}
