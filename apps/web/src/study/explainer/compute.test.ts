import { describe, expect, it } from "vitest";
import type { PlotNode } from "../plotTree";
import { geometry, random } from "./compute";
import { isExplainer, type ExplainerSpec, type Layer } from "./spec";

const spec = (over: Partial<ExplainerSpec> = {}): ExplainerSpec => ({
  x_label: "x",
  y_label: "y",
  x_min: 0,
  x_max: 10,
  y_min: null,
  y_max: null,
  parameters: [{ name: "lam", label: "λ", min: 0.5, max: 3, step: 0.5, value: 1 }],
  layers: [],
  readouts: [],
  ...over,
});
const density: PlotNode = ["*", "lam", ["exp", ["*", ["neg", "lam"], "x"]]];
const run = (layer: Layer, s = spec(), env = { lam: 1 }) => geometry(layer, s, env, random(1));

describe("explainer geometry", () => {
  it("integrates a shaded area between parameter bounds", () => {
    const g = run({ kind: "area", label: "P", tree: density, lower_tree: 1, upper_tree: 2 });
    expect(g.kind === "area" && g.value).toBeCloseTo(Math.exp(-1) - Math.exp(-2), 4);
  });

  it("sums highlighted stems of a pmf", () => {
    // Binomial(4, 0.5): P(X <= 1) = 5/16.
    const pmf: PlotNode = ["*", ["choose", 4, "x"], ["^", 0.5, 4]];
    const g = run({ kind: "stems", label: "pmf", tree: pmf, upper_tree: 1 }, spec({ x_max: 4 }));
    expect(g.kind === "stems" && g.sum).toBeCloseTo(5 / 16, 9);
  });

  it("inverts uniform draws into an exponential histogram", () => {
    const tree: PlotNode = ["/", ["neg", ["log", ["-", 1, "u"]]], "lam"];
    const g = run({ kind: "samples", label: "draws", tree, count_tree: 4000 }, spec(), { lam: 2 });
    if (g.kind !== "samples") throw new Error("samples");
    const first = g.bins[0]; // density near 0 is close to λ = 2
    expect(g.n).toBe(4000);
    expect(first.density).toBeGreaterThan(1.5);
    expect(first.density).toBeLessThan(2.3);
  });

  it("covers the true mean in about the confidence level of intervals", () => {
    const tree: PlotNode = ["+", 5, ["*", 2, "z"]];
    const layer: Layer = {
      kind: "intervals",
      label: "KI",
      tree,
      lower_tree: 5,
      upper_tree: 0.9,
      count_tree: 10,
    };
    const g = run(layer, spec({ x_min: 1, x_max: 100 }));
    if (g.kind !== "intervals") throw new Error("intervals");
    expect(g.rows).toHaveLength(100);
    expect(g.covered).toBeGreaterThan(80);
    expect(g.covered).toBeLessThan(98);
  });

  it("counts misses against a true value of zero", () => {
    const layer: Layer = {
      kind: "intervals",
      label: "KI",
      tree: "z",
      lower_tree: 0,
      upper_tree: 0.5,
      count_tree: 5,
    };
    const g = run(layer, spec({ x_min: 1, x_max: 100 }));
    if (g.kind !== "intervals") throw new Error("intervals");
    expect(g.truth).toBe(0);
    expect(g.rows.some((row) => row.covers === false)).toBe(true);
  });

  it("draws an autocorrelated series with complete batch means only", () => {
    const tree: PlotNode = ["+", ["*", 0.9, "prev"], "z"];
    const g = run(
      { kind: "series", label: "X", tree, batch_tree: 30 },
      spec({ x_min: 1, x_max: 100 }),
    );
    expect(g.kind === "series" && g.batches.length).toBe(3);
  });

  it("is reproducible for a seed and changes with it", () => {
    const layer: Layer = { kind: "samples", label: "u", tree: "u", count_tree: 50 };
    const a = geometry(layer, spec({ x_max: 1 }), {}, random(3));
    const b = geometry(layer, spec({ x_max: 1 }), {}, random(3));
    const c = geometry(layer, spec({ x_max: 1 }), {}, random(4));
    expect(a).toEqual(b);
    expect(a).not.toEqual(c);
  });
});

describe("explainer wire check", () => {
  it("accepts trees over the parameters and the layer's variables only", () => {
    const ok = spec({ layers: [{ kind: "curve", label: "f", tree: density }] });
    expect(isExplainer(ok)).toBe(true);
    const wrong = spec({ layers: [{ kind: "marker", label: "m", tree: "x" }] });
    expect(isExplainer(wrong)).toBe(false);
    const unknown = spec({ layers: [{ kind: "curve", label: "f", tree: ["*", "mu", "x"] }] });
    expect(isExplainer(unknown)).toBe(false);
  });
});
