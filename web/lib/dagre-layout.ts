import dagre from "@dagrejs/dagre";
import type { Node, Edge } from "@xyflow/react";
import type { ExplorerNode, ExplorerEdge } from "@/lib/types";

const NODE_WIDTH = 250;
const NODE_HEIGHT = 100;

export function layoutDiagram(
  nodes: ExplorerNode[],
  edges: ExplorerEdge[]
): { nodes: Node[]; edges: Edge[] } {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: "TB", nodesep: 60, ranksep: 80 });

  for (const node of nodes) {
    g.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT });
  }

  for (const edge of edges) {
    g.setEdge(edge.source, edge.target);
  }

  dagre.layout(g);

  const layoutNodes: Node[] = nodes.map((node) => {
    const pos = g.node(node.id);
    return {
      id: node.id,
      type: "explorer",
      position: {
        x: pos.x - NODE_WIDTH / 2,
        y: pos.y - NODE_HEIGHT / 2,
      },
      data: node,
    };
  });

  const layoutEdges: Edge[] = edges.map((edge, i) => ({
    id: `e-${edge.source}-${edge.target}-${i}`,
    source: edge.source,
    target: edge.target,
    label: edge.label || undefined,
    type: "smoothstep",
    animated: true,
    style: { stroke: "oklch(0.556 0 0)" },
    labelStyle: { fill: "oklch(0.708 0 0)", fontSize: 11 },
  }));

  return { nodes: layoutNodes, edges: layoutEdges };
}
