import type { CanvasComponentData } from "../canvas/canvasTypes";
import type { PlotSpec } from "./FunctionPlot";
import { isPlotNode } from "./plotTree";
type Block = {
  type: string;
  id: string;
  title?: string;
  prompt?: string;
  data:
    | { item_id: string; steps?: { title: string; text: string }[] }
    | { reveal: string }
    | PlotSpec
    | CanvasComponentData;
};
function validParameters(parameters: unknown) {
  return (
    !!parameters &&
    typeof parameters === "object" &&
    Object.entries(parameters).every(
      ([key, value]) => ["a", "b", "c"].includes(key) && Number.isFinite(value),
    )
  );
}
function validSteps(steps: unknown) {
  return (
    Array.isArray(steps) &&
    steps.length > 0 &&
    steps.every((s) => typeof s?.title === "string" && typeof s.text === "string")
  );
}
export function parseBlock(text: string): Block | null {
  try {
    const b = JSON.parse(text);
    if (
      !b ||
      b.version !== 1 ||
      typeof b.id !== "string" ||
      !b.id ||
      !b.data ||
      typeof b.data !== "object" ||
      [b.title, b.prompt].some((v) => v != null && typeof v !== "string")
    )
      return null;
    const data = b.data;
    switch (b.type) {
      case "faded_worked_example":
        return typeof data.item_id === "string" &&
          data.item_id &&
          (data.steps == null ? !!b.prompt : validSteps(data.steps))
          ? b
          : null;
      case "mcq_check":
      case "numeric_answer":
      case "formula_answer":
      case "ordering":
        return typeof data.item_id === "string" && data.item_id ? b : null;
      case "predict_reveal":
        return !("item_id" in data) && typeof data.reveal === "string" ? b : null;
      case "function_plot":
        return !("item_id" in data || "reveal" in data) &&
          typeof data.expression === "string" &&
          isPlotNode(data.tree) &&
          validParameters(data.parameters)
          ? b
          : null;
      case "step_trace":
        return !("item_id" in data || "reveal" in data || "tree" in data) && validSteps(data.steps)
          ? b
          : null;
      default:
        return null;
    }
  } catch {
    return null;
  }
}
