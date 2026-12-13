import type { PlotNode, PlotParameters } from "../plotTree";
type Axes = { x_label: string; y_label: string };
export type Curve = Axes &
  (
    | {
        type: "function_plot";
        tree: PlotNode;
        expression: string;
        parameters: PlotParameters;
        x_min: number;
        x_max: number;
      }
    | { type: "steps"; points: { x: number; y: number }[] }
  );
export type Flow = {
  type: "flow";
  nodes: { id: string; label: string }[];
  edges: { from: string; to: string; label?: string | null }[];
  layout: "line" | "tree" | "cycle";
};
export type Visual =
  | Curve
  | Flow
  | { type: "bars"; bars: { label: string; value: number }[]; cumulative: boolean }
  | { type: "timeline"; events: { when: string; label: string }[] }
  | { type: "formula"; tex: string }
  | { type: "typographic" };
