"use client";

import { memo } from "react";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import type { ExplorerNode as ExplorerNodeData } from "@/lib/types";
import { cn } from "@/lib/utils";

const borderColors: Record<string, string> = {
  input: "border-l-blue-500",
  step: "border-l-zinc-400",
  decision: "border-l-amber-500",
  output: "border-l-emerald-500",
  store: "border-l-purple-500",
};

function ExplorerNodeComponent({ data }: NodeProps) {
  const node = data as unknown as ExplorerNodeData;
  const borderColor = borderColors[node.node_type] || borderColors.step;

  return (
    <>
      <Handle type="target" position={Position.Top} className="!bg-zinc-500 !w-2 !h-2" />
      <div
        className={cn(
          "rounded-lg border border-border bg-card/80 backdrop-blur-sm px-4 py-3 w-[250px] cursor-pointer",
          "hover:bg-card hover:border-ring transition-colors",
          "border-l-[3px]",
          borderColor,
        )}
      >
        <p className="text-sm font-semibold text-foreground text-center leading-tight">
          {node.label}
        </p>
        <p className="mt-1 text-xs text-muted-foreground text-center line-clamp-2">
          {node.description}
        </p>
      </div>
      <Handle type="source" position={Position.Bottom} className="!bg-zinc-500 !w-2 !h-2" />
    </>
  );
}

export const ExplorerNode = memo(ExplorerNodeComponent);
