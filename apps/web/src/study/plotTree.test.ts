import { describe, expect, it } from "vitest";
import { evaluate, isPlotNode } from "./plotTree";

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
});
