// Evaluates the server-parsed plot tree (see apps/api/.../plot_expression.py). The browser
// never parses or evaluates expression text; unknown nodes evaluate to NaN.
export type PlotNode = number | string | [string, ...PlotNode[]];
export type PlotParameters = Partial<Record<"a" | "b" | "c", number>>;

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
};
const BINARY: Record<string, (u: number, v: number) => number> = {
  "+": (u, v) => u + v,
  "-": (u, v) => u - v,
  "*": (u, v) => u * v,
  "/": (u, v) => u / v,
  "^": (u, v) => Math.pow(u, v),
  max: Math.max,
  min: Math.min,
};

export function isPlotNode(node: unknown, depth = 0): node is PlotNode {
  if (depth > 40) return false;
  if (typeof node === "number") return Number.isFinite(node);
  if (typeof node === "string") return ["x", "a", "b", "c", "pi", "e"].includes(node);
  if (!Array.isArray(node) || typeof node[0] !== "string") return false;
  const arity = node[0] in UNARY ? 1 : node[0] in BINARY ? 2 : -1;
  return node.length === arity + 1 && node.slice(1).every((n) => isPlotNode(n, depth + 1));
}

export function evaluate(node: PlotNode, x: number, params: PlotParameters): number {
  if (typeof node === "number") return node;
  if (typeof node === "string") {
    if (node === "x") return x;
    if (node === "pi") return Math.PI;
    if (node === "e") return Math.E;
    return params[node as "a" | "b" | "c"] ?? NaN;
  }
  const [op, ...args] = node;
  const values = args.map((arg) => evaluate(arg, x, params));
  if (op in UNARY && values.length === 1) return UNARY[op](values[0]);
  if (op in BINARY && values.length === 2) return BINARY[op](values[0], values[1]);
  return NaN;
}
