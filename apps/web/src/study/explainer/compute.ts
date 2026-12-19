// Pure geometry of explainer layers for given slider values. Random layers use a seeded
// generator so a redraw is reproducible until the learner asks for new draws.
import { evaluateIn, type PlotEnv, type PlotNode } from "../plotTree";
import { tInv } from "../plotMath";
import type { ExplainerSpec, Layer } from "./spec";

type Point = [number, number];
export type Geometry =
  | { kind: "curve"; label: string; points: Point[] }
  | { kind: "stems"; label: string; points: Point[]; range: Point | null; sum: number | null }
  | { kind: "area"; label: string; points: Point[]; range: Point; value: number }
  | {
      kind: "samples";
      label: string;
      bins: { x0: number; x1: number; density: number }[];
      n: number;
    }
  | {
      kind: "series";
      label: string;
      points: Point[];
      batches: { x0: number; x1: number; mean: number }[];
    }
  | {
      kind: "intervals";
      label: string;
      rows: { x: number; lo: number; hi: number; mean: number; covers: boolean | null }[];
      truth: number | null;
      covered: number;
    }
  | { kind: "marker"; label: string; x: number }
  | { kind: "level"; label: string; y: number };

const LIMIT = 1e6; // values beyond this (poles, overflow) are drawn as gaps
const GRID = 400;

export function random(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function seedOf(text: string, round: number): number {
  let h = 2166136261 ^ round;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

function draw(rand: () => number): PlotEnv {
  const u = Math.min(1 - 1e-12, Math.max(1e-12, rand()));
  const z = Math.sqrt(-2 * Math.log(Math.max(1e-12, rand()))) * Math.cos(2 * Math.PI * rand());
  return { u, z };
}

const clean = (v: number) => (Number.isFinite(v) && Math.abs(v) <= LIMIT ? v : NaN);
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const opt = (tree: PlotNode | undefined, env: PlotEnv, fallback: number) => {
  const v = tree === undefined ? fallback : evaluateIn(tree, env);
  return Number.isFinite(v) ? v : fallback;
};

function integers(spec: ExplainerSpec, cap: number): number[] {
  const start = Math.ceil(spec.x_min);
  const count = clamp(Math.floor(spec.x_max) - start + 1, 0, cap);
  return Array.from({ length: count }, (_, i) => start + i);
}

function grid(lo: number, hi: number, tree: PlotNode, env: PlotEnv): Point[] {
  return Array.from({ length: GRID + 1 }, (_, i) => {
    const x = lo + ((hi - lo) * i) / GRID;
    return [x, clean(evaluateIn(tree, { ...env, x }))];
  });
}

function histogram(values: number[], spec: ExplainerSpec) {
  const n = values.length;
  const integral = values.every(Number.isInteger);
  const lo = integral ? Math.floor(spec.x_min) - 0.5 : spec.x_min;
  const width = integral ? 1 : (spec.x_max - spec.x_min) / clamp(Math.round(Math.sqrt(n)), 10, 48);
  const count = clamp(Math.ceil((spec.x_max - lo) / width), 1, 400);
  const tally = new Array<number>(count).fill(0);
  for (const v of values) {
    const i = Math.floor((v - lo) / width);
    if (i >= 0 && i < count) tally[i]++;
  }
  return tally.map((t, i) => ({
    x0: lo + i * width,
    x1: lo + (i + 1) * width,
    density: n ? t / (n * width) : 0,
  }));
}

export function geometry(
  layer: Layer,
  spec: ExplainerSpec,
  env: PlotEnv,
  rand: () => number,
): Geometry {
  const { kind, label, tree } = layer;
  switch (kind) {
    case "marker":
      return { kind, label, x: evaluateIn(tree, env) };
    case "level":
      return { kind, label, y: evaluateIn(tree, env) };
    case "curve":
      return { kind, label, points: grid(spec.x_min, spec.x_max, tree, env) };
    case "area": {
      const range: Point = [
        opt(layer.lower_tree, env, spec.x_min),
        opt(layer.upper_tree, env, spec.x_max),
      ];
      const points = range[0] < range[1] ? grid(range[0], range[1], tree, env) : [];
      let value = 0;
      for (let i = 1; i < points.length; i++)
        value += ((points[i][0] - points[i - 1][0]) * (points[i][1] + points[i - 1][1])) / 2;
      return { kind, label, points, range, value };
    }
    case "stems": {
      const points = integers(spec, 400).map((x): Point => [
        x,
        clean(evaluateIn(tree, { ...env, x })),
      ]);
      const marked = layer.lower_tree !== undefined || layer.upper_tree !== undefined;
      const range: Point | null = marked
        ? [opt(layer.lower_tree, env, -Infinity), opt(layer.upper_tree, env, Infinity)]
        : null;
      const sum = range
        ? points.reduce(
            (s, [x, y]) => (x >= range[0] && x <= range[1] && Number.isFinite(y) ? s + y : s),
            0,
          )
        : null;
      return { kind, label, points, range, sum };
    }
    case "samples": {
      const n = Math.round(clamp(opt(layer.count_tree, env, 1000), 2, 5000));
      const values: number[] = [];
      for (let i = 0; i < n; i++) {
        const v = evaluateIn(tree, { ...env, ...draw(rand) });
        if (Number.isFinite(v)) values.push(v);
      }
      return { kind, label, bins: histogram(values, spec), n: values.length };
    }
    case "series": {
      let prev = opt(layer.lower_tree, env, 0);
      const points = integers(spec, 2000).map((x): Point => {
        prev = clean(evaluateIn(tree, { ...env, ...draw(rand), prev, x }));
        return [x, prev];
      });
      const size =
        layer.batch_tree !== undefined
          ? Math.round(clamp(opt(layer.batch_tree, env, 0), 0, points.length))
          : 0;
      const batches = [];
      for (let i = 0; size >= 1 && i + size <= points.length; i += size) {
        const slice = points.slice(i, i + size);
        const mean = slice.reduce((s, p) => s + p[1], 0) / size;
        batches.push({ x0: slice[0][0], x1: slice[size - 1][0], mean });
      }
      return { kind, label, points, batches };
    }
    case "intervals": {
      const n = Math.round(clamp(opt(layer.count_tree, env, 10), 2, 200));
      const level = clamp(opt(layer.upper_tree, env, 0.95), 0.01, 0.999);
      const truth = layer.lower_tree === undefined ? NaN : evaluateIn(layer.lower_tree, env);
      const q = tInv((1 + level) / 2, n - 1);
      const rows = integers(spec, 100).map((x) => {
        const values = Array.from({ length: n }, () => evaluateIn(tree, { ...env, ...draw(rand) }));
        const mean = values.reduce((s, v) => s + v, 0) / n;
        const sd = Math.sqrt(values.reduce((s, v) => s + (v - mean) ** 2, 0) / (n - 1));
        const half = (q * sd) / Math.sqrt(n);
        const covers = Number.isFinite(truth) ? mean - half <= truth && truth <= mean + half : null;
        return { x, lo: mean - half, hi: mean + half, mean, covers };
      });
      const covered = rows.filter((r) => r.covers).length;
      return { kind, label, rows, truth: Number.isFinite(truth) ? truth : null, covered };
    }
  }
}

/** Every y value a layer draws, for fitting the vertical axis. */
export function yValues(g: Geometry): number[] {
  switch (g.kind) {
    case "curve":
    case "series":
      return g.points.map((p) => p[1]);
    case "area":
    case "stems":
      return [0, ...g.points.map((p) => p[1])];
    case "samples":
      return [0, ...g.bins.map((b) => b.density)];
    case "intervals":
      return g.rows.flatMap((r) => [r.lo, r.hi]);
    case "level":
      return [g.y];
    case "marker":
      return [];
  }
}
