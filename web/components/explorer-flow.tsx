"use client";

import { useCallback } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  type Node,
  type Edge,
  type NodeMouseHandler,
} from "@xyflow/react";
import { ExplorerNode } from "@/components/explorer-node";

const nodeTypes = { explorer: ExplorerNode };

interface ExplorerFlowProps {
  nodes: Node[];
  edges: Edge[];
  onNodeClick: (nodeId: string) => void;
}

export function ExplorerFlow({ nodes, edges, onNodeClick }: ExplorerFlowProps) {
  const handleNodeClick: NodeMouseHandler = useCallback(
    (_event, node) => {
      onNodeClick(node.id);
    },
    [onNodeClick]
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodeClick={handleNodeClick}
      fitView
      colorMode="dark"
      proOptions={{ hideAttribution: true }}
      nodesDraggable={false}
      nodesConnectable={false}
      minZoom={0.3}
      maxZoom={2}
    >
      <Background variant="dots" gap={16} size={1} color="oklch(0.269 0 0)" />
      <Controls
        showInteractive={false}
        className="!bg-card !border-border !rounded-lg [&>button]:!bg-card [&>button]:!border-border [&>button]:!text-foreground [&>button:hover]:!bg-accent"
      />
      <MiniMap
        nodeStrokeWidth={2}
        maskColor="rgba(0, 0, 0, 0.6)"
        className="!bg-card !border-border !rounded-lg"
      />
    </ReactFlow>
  );
}
