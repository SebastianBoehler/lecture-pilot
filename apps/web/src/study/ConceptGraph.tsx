import { useQuery } from "@tanstack/react-query";
import { ReactFlow, MarkerType } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import ELK from "elkjs/lib/elk.bundled";
import type { Evidence, Graph } from "./types";
import { Loading, percent } from "./ui";
export default function ConceptGraph({
  graph,
  select,
  labels,
}: {
  graph: Graph;
  select: (id: string) => void;
  labels: Record<Evidence, string>;
}) {
  const edges = graph.edges
    .filter((e) => e.kind === "prerequisite")
    .map((e, i) => ({
      id: "edge" + i,
      source: e.from,
      target: e.to,
      markerEnd: { type: MarkerType.ArrowClosed },
    }));
  const layout = useQuery({
    queryKey: ["elk", graph],
    queryFn: async () => {
      const result = await new ELK().layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": "DOWN",
          "elk.spacing.nodeNode": "32",
        },
        children: graph.concepts.map((x) => ({ id: x.id, width: 210, height: 100 })),
        edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
      });
      return result.children!.map((n) => ({ id: n.id, position: { x: n.x!, y: n.y! } }));
    },
  });
  if (!layout.data) return <Loading query={layout} />;
  const byId = new Map(graph.concepts.map((x) => [x.id, x]));
  const nodes = layout.data.map((n) => {
    const x = byId.get(n.id)!;
    return {
      ...n,
      className: "concept " + x.evidence_state,
      style: { width: 210, height: 100 },
      data: {
        label: (
          <button onClick={() => select(n.id)}>
            {x.title}
            <br />
            {percent(x.exam_weight)} · {labels[x.evidence_state]}
          </button>
        ),
      },
    };
  });
  return (
    <div className="study-graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        minZoom={0.05}
      />
    </div>
  );
}
