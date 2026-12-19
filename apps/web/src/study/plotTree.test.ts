import { describe, expect, it } from "vitest";
import { evaluate, evaluateIn, isPlotNode } from "./plotTree";

describe("plot tree", () => {
  it("evaluates ReLU and a parameterised sigmoid", () => {
    const relu = ["max", 0, "x"] as const;
    expect(evaluate([...relu], -2, {})).toBe(0);
    expect(evaluate([...relu], 3, {})).toBe(3);
    const sigmoid = ["/", "a", ["+", 1, ["exp", ["*", ["neg", "b"], "x"]]]] as never;
    expect(evaluate(sigmoid, 0, { a: 2, b: 1 })).toBeCloseTo(1);
  });

  it("rejects unknown operations, names and arities", () => {
    expect(isPlotNode(["max", 0, "x"])).toBe(true);
    expect(isPlotNode(["eval", "x"])).toBe(false);
    expect(isPlotNode(["sin", "x", "x"])).toBe(false);
    expect(isPlotNode("window")).toBe(false);
    expect(isPlotNode(Infinity)).toBe(false);
  });

  it("evaluates statistics functions like the server", () => {
    // Values from scipy.stats: t.ppf(0.975, 4), t.cdf(2, 10), norm.ppf(0.975).
    expect(evaluateIn(["t_inv", 0.975, 4], {})).toBeCloseTo(2.776445, 5);
    expect(evaluateIn(["t_cdf", 2, 10], {})).toBeCloseTo(0.963306, 5);
    expect(evaluateIn(["norm_inv", 0.975], {})).toBeCloseTo(1.959964, 5);
    expect(evaluateIn(["norm_cdf", 1.959964], {})).toBeCloseTo(0.975, 6);
    expect(evaluateIn(["choose", 10, 3], {})).toBe(120);
    expect(evaluateIn(["fact", 5], {})).toBe(120);
    expect(evaluateIn(["gamma", 0.5], {})).toBeCloseTo(Math.sqrt(Math.PI), 9);
    expect(evaluateIn(["step", ["neg", 0.1]], {})).toBe(0);
  });

  it("binds only the names a role allows", () => {
    expect(isPlotNode(["*", "lam", "x"], ["x", "lam"])).toBe(true);
    expect(isPlotNode(["*", "lam", "x"])).toBe(false);
    expect(isPlotNode(["constructor", 1])).toBe(false);
    expect(evaluateIn("toString", {})).toBeNaN();
  });
});
