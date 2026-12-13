import type { ComponentType, ReactNode } from "react";

import { InteractiveChart } from "./CanvasInteractiveChart";
import { MechanismComparison } from "./CanvasMechanismComparison";
import { ProcessExplorer } from "./CanvasProcessExplorer";
import { VisualArtifact } from "./CanvasVisualArtifact";
import { useI18n } from "../i18n/i18n";
import type { CanvasBlock } from "../shared/types";

export type ComponentRendererProps = {
  block: CanvasBlock;
  className: string;
  sourceMarker: ReactNode;
};

const componentRegistry: Record<string, ComponentType<ComponentRendererProps>> = {
  interactive_chart: InteractiveChart,
  process_explorer: ProcessExplorer,
  visual_artifact: VisualArtifact,
  mechanism_comparison: MechanismComparison,
};

export function ComponentBlock({ block, className, sourceMarker }: ComponentRendererProps) {
  const { t } = useI18n();
  const Renderer = componentRegistry[block.component_type || ""];
  if (Renderer) return <Renderer block={block} className={className} sourceMarker={sourceMarker} />;
  return (
    <aside className={`${className} canvas-component canvas-component-unsupported`} id={block.id}>
      <div className="canvas-learning-label">{t("component.unsupported.label")}</div>
      <strong>{block.caption || block.component_id || t("component.unsupported.title")}</strong>
      <p>
        {t("component.unsupported.message")} <code>{block.component_type || "unknown"}</code>
      </p>
      {sourceMarker}
    </aside>
  );
}
