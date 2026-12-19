// Wire shape of a lesson explainer (apps/api/.../explainer.py) and its structural check.
// Trees are evaluated only with the names their role allows.
import { isPlotNode, type PlotNode } from "../plotTree";

export type Parameter = {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  value: number;
};
export type LayerKind =
  "curve" | "stems" | "area" | "samples" | "series" | "intervals" | "marker" | "level";
export type Layer = {
  kind: LayerKind;
  label: string;
  tree: PlotNode;
  lower_tree?: PlotNode;
  upper_tree?: PlotNode;
  count_tree?: PlotNode;
  batch_tree?: PlotNode;
};
export type Readout = { label: string; tree: PlotNode };
export type ExplainerSpec = {
  x_label: string;
  y_label: string;
  x_min: number;
  x_max: number;
  y_min: number | null;
  y_max: number | null;
  parameters: Parameter[];
  layers: Layer[];
  readouts: Readout[];
};

const VARIABLES: Record<LayerKind, string[]> = {
  curve: ["x"],
  stems: ["x"],
  area: ["x"],
  samples: ["u", "z"],
  series: ["x", "u", "z", "prev"],
  intervals: ["u", "z"],
  marker: [],
  level: [],
};
const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const text = (v: unknown) => typeof v === "string" && v.length > 0;

function validParameter(p: unknown): p is Parameter {
  const q = p as Parameter;
  return (
    !!q &&
    /^[a-z][a-z0-9]{0,7}$/.test(q.name) &&
    text(q.label) &&
    [q.min, q.max, q.step, q.value].every(finite) &&
    q.min < q.max &&
    q.step > 0 &&
    q.min <= q.value &&
    q.value <= q.max
  );
}

export function isExplainer(value: unknown): value is ExplainerSpec {
  const s = value as ExplainerSpec;
  if (!s || typeof s !== "object" || !text(s.x_label) || !text(s.y_label)) return false;
  if (!finite(s.x_min) || !finite(s.x_max) || s.x_min >= s.x_max) return false;
  if (![s.y_min, s.y_max].every((v) => v === null || finite(v))) return false;
  if (!Array.isArray(s.parameters) || !s.parameters.every(validParameter)) return false;
  const names = s.parameters.map((p) => p.name);
  if (!Array.isArray(s.readouts) || !Array.isArray(s.layers) || s.layers.length === 0) return false;
  const readoutsOk = s.readouts.every((r) => text(r?.label) && isPlotNode(r.tree, names));
  return (
    readoutsOk &&
    s.layers.every(
      (layer) =>
        !!layer &&
        layer.kind in VARIABLES &&
        text(layer.label) &&
        isPlotNode(layer.tree, [...names, ...VARIABLES[layer.kind]]) &&
        (["lower_tree", "upper_tree", "count_tree", "batch_tree"] as const).every(
          (key) => layer[key] === undefined || isPlotNode(layer[key], names),
        ),
    )
  );
}
