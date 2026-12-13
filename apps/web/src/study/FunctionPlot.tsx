import { useEffect, useRef, useState } from "react";
import { plot, line, ruleY } from "@observablehq/plot";
import { useCopy } from "./ui";
import { evaluate, type PlotNode, type PlotParameters } from "./plotTree";

export type PlotSpec = { expression: string; tree: PlotNode; parameters: PlotParameters };
const LIMIT = 1e6; // values beyond this (poles, overflow) are drawn as gaps

export default function FunctionPlot({ spec, title }: { spec: PlotSpec; title?: string }) {
  const c = useCopy();
  const keys = (["a", "b", "c"] as const).filter((key) => key in spec.parameters);
  const [params, change] = useState<PlotParameters>(spec.parameters);
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(keys.map((key) => [key, String(spec.parameters[key])])),
  );
  const target = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const points = Array.from({ length: 401 }, (_, i) => {
      const x = i / 40 - 5;
      const y = evaluate(spec.tree, x, params);
      return [x, Number.isFinite(y) && Math.abs(y) <= LIMIT ? y : NaN];
    });
    if (points.filter((p) => Number.isFinite(p[1])).length < 2) {
      setError(true);
      target.current?.replaceChildren();
      return;
    }
    setError(false);
    const el = plot({
      height: 280,
      grid: true,
      style: { background: "transparent", color: "currentColor" },
      marks: [ruleY([0]), line(points, { stroke: "var(--color-accent-primary)" })],
    });
    target.current?.replaceChildren(el);
    return () => el.remove();
  }, [params, spec.tree]);
  const shown = keys.map((key) => `${key} = ${params[key]}`).join(", ");
  return (
    <figure>
      <figcaption>
        {title} · f(x) = {spec.expression}
      </figcaption>
      <div
        role="img"
        aria-label={`f(x) = ${spec.expression}, x ∈ [−5, 5]${shown ? ", " + shown : ""}`}
        ref={target}
      />
      {error && <p role="alert">{c("Values out of range", "Werte außerhalb des Bereichs")}</p>}
      {keys.length > 0 && (
        <div className="row">
          {keys.map((key) => (
            <label key={key}>
              {key}{" "}
              <input
                type="number"
                step="0.1"
                value={values[key]}
                onChange={(e) => {
                  setValues({ ...values, [key]: e.target.value });
                  if (Number.isFinite(e.target.valueAsNumber))
                    change({ ...params, [key]: e.target.valueAsNumber });
                }}
              />
            </label>
          ))}
        </div>
      )}
    </figure>
  );
}
