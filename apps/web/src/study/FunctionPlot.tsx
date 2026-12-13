import { useEffect, useRef, useState } from "react";
import { plot, line, ruleY } from "@observablehq/plot";
import { useCopy } from "./ui";
export type PlotSpec = {
  function: "linear" | "quadratic" | "sine" | "exponential";
  a: number;
  b: number;
  c: number;
};

export default function FunctionPlot({ spec, title }: { spec: PlotSpec; title?: string }) {
  const c = useCopy();
  const [params, change] = useState(spec);
  const [values, setValues] = useState({ a: String(spec.a), b: String(spec.b), c: String(spec.c) });
  const target = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const { a, b, c: k } = params;
    const f = {
      linear: (x: number) => a * x + b,
      quadratic: (x: number) => a * x * x + b * x + k,
      sine: (x: number) => a * Math.sin(b * x) + k,
      exponential: (x: number) => a * Math.exp(b * x) + k,
    }[params.function];
    const points = Array.from({ length: 401 }, (_, i) => {
      const x = i / 40 - 5;
      return [x, f(x)];
    });
    if (points.some((p) => !Number.isFinite(p[1]))) {
      setError(true);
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
  }, [params]);
  const names = {
    linear: "ax + b",
    quadratic: "ax² + bx + c",
    sine: "a sin(bx) + c",
    exponential: "a exp(bx) + c",
  };
  return (
    <figure>
      <figcaption>
        {title} · f(x) = {names[spec.function]}
      </figcaption>
      <div
        role="img"
        aria-label={
          "f(x) = " +
          names[spec.function] +
          ", x ∈ [−5, 5], a = " +
          params.a +
          ", b = " +
          params.b +
          (spec.function === "linear" ? "" : ", c = " + params.c)
        }
        ref={target}
      />
      {error && <p role="alert">{c("Values out of range", "Werte außerhalb des Bereichs")}</p>}
      <div className="row">
        {(["a", "b", "c"] as const)
          .filter((key) => key !== "c" || spec.function !== "linear")
          .map((key) => (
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
    </figure>
  );
}
