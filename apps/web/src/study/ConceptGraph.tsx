import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { ReactFlow, MarkerType, useReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import ELK from "elkjs/lib/elk-api";
import workerUrl from "elkjs/lib/elk-worker.min.js?url";
import type { Evidence, Graph } from "./types";
import { Loading, percent } from "./ui";
export default function ConceptGraph({
  graph,
  select,
  evidence,
}: {
  graph: Graph;
  select: (id: string) => void;
  evidence: (state: Evidence, passes: number) => string;
}) {
  const edges = graph.edges.map((e, i) => ({
    id: "edge" + i,
    source: e.from,
    target: e.to,
    markerEnd: e.kind === "prerequisite" ? { type: MarkerType.ArrowClosed } : undefined,
    style: e.kind === "confusable" ? { strokeDasharray: "5 4" } : undefined,
  }));
  const layout = useQuery({
    queryKey: ["elk", graph],
    staleTime: Infinity,
    queryFn: async () => {
      const elk = new ELK({ workerUrl });
      try {
        const result = await elk.layout({
          id: "root",
          layoutOptions: {
            "elk.algorithm": "layered",
            "elk.direction": "DOWN",
            "elk.spacing.nodeNode": "32",
          },
          children: graph.concepts.map((x) => ({ id: x.id, width: 210, height: 100 })),
          edges: edges
            .filter((e) => !!e.markerEnd)
            .map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
        });
        return result.children!.map((n) => ({ id: n.id, position: { x: n.x!, y: n.y! } }));
      } finally {
        elk.terminateWorker();
      }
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
            {percent(x.exam_weight)} · {evidence(x.evidence_state, x.delayed_passes)}
          </button>
        ),
      },
    };
  });
  return (
    <div className="study-graph">
      <ReactFlow
        nodesFocusable={false}
        nodes={nodes}
        edges={edges}
        fitView
        fitViewOptions={{ maxZoom: 1 }}
        nodesDraggable={false}
        nodesConnectable={false}
        minZoom={0.05}
      >
        <FitGraph />
      </ReactFlow>
    </div>
  );
}

function FitGraph() {
  const target = useRef<HTMLSpanElement>(null);
  const { fitView } = useReactFlow();
  useEffect(() => {
    const container = target.current?.closest(".study-graph");
    if (!container) return;
    const observer = new ResizeObserver(() => void fitView({ maxZoom: 1 }));
    observer.observe(container);
    return () => observer.disconnect();
  }, [fitView]);
  return <span ref={target} hidden />;
}
