// Evaluates the server-parsed plot tree (see apps/api/.../plot_expression.py). The browser
// never parses or evaluates expression text; unknown nodes evaluate to NaN.
import { choose, erf, gamma, lgamma, normInv, tCdf, tInv } from "./plotMath";

export type PlotNode = number | string | [string, ...PlotNode[]];
export type PlotParameters = Partial<Record<"a" | "b" | "c", number>>;
export type PlotEnv = Record<string, number>;
const DEFAULT_NAMES = ["x", "a", "b", "c", "pi", "e"];

const UNARY: Record<string, (v: number) => number> = {
  neg: (v) => -v,
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  tanh: Math.tanh,
  exp: Math.exp,
  log: Math.log,
  sqrt: Math.sqrt,
  abs: Math.abs,
  floor: Math.floor,
  ceil: Math.ceil,
  round: (v) => Math.floor(v + 0.5),
  sign: Math.sign,
  step: (v) => (v >= 0 ? 1 : 0),
  gamma,
  lgamma,
  fact: (v) => gamma(v + 1),
  erf,
  norm_cdf: (v) => 0.5 * (1 + erf(v / Math.SQRT2)),
  norm_inv: normInv,
};
const BINARY: Record<string, (u: number, v: number) => number> = {
  "+": (u, v) => u + v,
  "-": (u, v) => u - v,
  "*": (u, v) => u * v,
  "/": (u, v) => u / v,
  "^": (u, v) => Math.pow(u, v),
  max: Math.max,
  min: Math.min,
  choose,
  t_cdf: tCdf,
  t_inv: tInv,
};

/** A well-formed tree over `names` (the variables and parameters its role allows). */
export function isPlotNode(
  node: unknown,
  names: readonly string[] = DEFAULT_NAMES,
  depth = 0,
): node is PlotNode {
  if (depth > 40) return false;
  if (typeof node === "number") return Number.isFinite(node);
  if (typeof node === "string") return names.includes(node) || node === "pi" || node === "e";
  if (!Array.isArray(node) || typeof node[0] !== "string") return false;
  const arity = Object.hasOwn(UNARY, node[0]) ? 1 : Object.hasOwn(BINARY, node[0]) ? 2 : -1;
  return node.length === arity + 1 && node.slice(1).every((n) => isPlotNode(n, names, depth + 1));
}

export function evaluateIn(node: PlotNode, env: PlotEnv): number {
  if (typeof node === "number") return node;
  if (typeof node === "string") {
    if (Object.hasOwn(env, node)) return env[node];
    if (node === "pi") return Math.PI;
    if (node === "e") return Math.E;
    return NaN;
  }
  const [op, ...args] = node;
  const values = args.map((arg) => evaluateIn(arg, env));
  if (Object.hasOwn(UNARY, op) && values.length === 1) return UNARY[op](values[0]);
  if (Object.hasOwn(BINARY, op) && values.length === 2) return BINARY[op](values[0], values[1]);
  return NaN;
}

export function evaluate(node: PlotNode, x: number, params: PlotParameters): number {
  return evaluateIn(node, { ...(params as PlotEnv), x });
}
