import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { plot, line, ruleY } from "@observablehq/plot";
import { useCopy } from "./ui";
import { evaluate, type PlotNode, type PlotParameters } from "./plotTree";

export type PlotSpec = {
  expression: string;
  tree: PlotNode;
  parameters: PlotParameters;
  x_min?: number;
  x_max?: number;
  x_label?: string | null;
  y_label?: string | null;
};
const LIMIT = 1e6; // values beyond this (poles, overflow) are drawn as gaps

export default function FunctionPlot({
  spec,
  title,
  onReady,
  onError,
}: {
  spec: PlotSpec;
  title?: string | null;
  onReady?: (element: HTMLElement) => void;
  onError?: () => void;
}) {
  const c = useCopy();
  const keys = (["a", "b", "c"] as const).filter((key) => key in spec.parameters);
  const [params, change] = useState<PlotParameters>(spec.parameters);
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(keys.map((key) => [key, String(spec.parameters[key])])),
  );
  const target = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  const [table, setTable] = useState(false);
  const [low, high] = [spec.x_min ?? -5, spec.x_max ?? 5];
  const points = useMemo(
    () =>
      Array.from({ length: 401 }, (_, i) => {
        const x = low + ((high - low) * i) / 400;
        const y = evaluate(spec.tree, x, params);
        return [x, Number.isFinite(y) && Math.abs(y) <= LIMIT ? y : NaN];
      }),
    [low, high, params, spec.tree],
  );
  const callbacks = useRef({ onReady, onError });
  useLayoutEffect(() => {
    callbacks.current = { onReady, onError };
  });
  useEffect(() => {
    if (points.filter((p) => Number.isFinite(p[1])).length < 2) {
      setError(true);
      target.current?.replaceChildren();
      callbacks.current.onError?.();
      return;
    }
    setError(false);
    const el = plot({
      height: 280,
      grid: true,
      x: { label: spec.x_label ?? "x" },
      y: { label: spec.y_label ?? "f(x)" },
      style: { background: "transparent", color: "currentColor" },
      marks: [ruleY([0]), line(points, { stroke: "var(--color-accent-primary)" })],
    });
    target.current?.replaceChildren(el);
    if (target.current) callbacks.current.onReady?.(target.current);
    return () => el.remove();
  }, [points, spec.x_label, spec.y_label]);
  const shown = keys.map((key) => `${key} = ${params[key]}`).join(", ");
  return (
    <figure>
      <figcaption>
        {title} · f(x) = {spec.expression}
      </figcaption>
      <div
        role="img"
        aria-label={`f(x) = ${spec.expression}, x ∈ [${low}, ${high}]${shown ? ", " + shown : ""}`}
        ref={target}
      />
      {error && <p role="alert">{c("Values out of range", "Werte außerhalb des Bereichs")}</p>}
      <button type="button" aria-expanded={table} onClick={() => setTable(!table)}>
        {c("Values", "Werte")}
      </button>
      {table && (
        <table>
          <thead>
            <tr>
              <th scope="col">{spec.x_label ?? "x"}</th>
              <th scope="col">{spec.y_label ?? "f(x)"}</th>
            </tr>
          </thead>
          <tbody>
            {points
              .filter((_, i) => i % 40 === 0)
              .map(([x, y]) => (
                <tr key={x}>
                  <td>{+x.toPrecision(4)}</td>
                  <td>{Number.isFinite(y) ? +y.toPrecision(4) : "–"}</td>
                </tr>
              ))}
          </tbody>
        </table>
      )}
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
