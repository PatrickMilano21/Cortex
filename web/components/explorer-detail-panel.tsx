"use client";

import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from "@/components/ui/sheet";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import type { ExplorerNode, ExplorerEdge } from "@/lib/types";

interface ExplorerDetailPanelProps {
  node: ExplorerNode | null;
  edges: ExplorerEdge[];
  nodes: ExplorerNode[];
  open: boolean;
  onClose: () => void;
}

const typeBadgeColors: Record<string, string> = {
  input: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  step: "bg-zinc-500/20 text-zinc-300 border-zinc-500/30",
  decision: "bg-amber-500/20 text-amber-400 border-amber-500/30",
  output: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  store: "bg-purple-500/20 text-purple-400 border-purple-500/30",
};

export function ExplorerDetailPanel({ node, edges, nodes, open, onClose }: ExplorerDetailPanelProps) {
  if (!node) return null;

  const incomingEdges = edges.filter((e) => e.target === node.id);
  const outgoingEdges = edges.filter((e) => e.source === node.id);

  const getNodeLabel = (id: string) => nodes.find((n) => n.id === id)?.label || id;

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-md overflow-hidden p-0">
        <ScrollArea className="h-full">
          <div className="p-6 space-y-5">
            <SheetHeader>
              <SheetTitle className="text-left leading-tight">{node.label}</SheetTitle>
              <SheetDescription className="text-left sr-only">Node details</SheetDescription>
            </SheetHeader>

            {/* Type badge */}
            <Badge className={typeBadgeColors[node.node_type] || typeBadgeColors.step}>
              {node.node_type}
            </Badge>

            {/* Description */}
            <div>
              <h3 className="mb-1 text-sm font-medium text-muted-foreground">Description</h3>
              <p className="text-sm">{node.description}</p>
            </div>

            {/* Details */}
            {node.details && (
              <div>
                <h3 className="mb-1 text-sm font-medium text-muted-foreground">Details</h3>
                <p className="text-sm leading-relaxed">{node.details}</p>
              </div>
            )}

            {/* Related Files */}
            {node.related_files.length > 0 && (
              <>
                <Separator />
                <div>
                  <h3 className="mb-2 text-sm font-medium text-muted-foreground">Related Files</h3>
                  <div className="space-y-1">
                    {node.related_files.map((f) => (
                      <code key={f} className="block text-xs bg-muted/30 rounded px-2 py-1 text-muted-foreground">
                        {f}
                      </code>
                    ))}
                  </div>
                </div>
              </>
            )}

            {/* Tags */}
            {node.tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {node.tags.map((tag) => (
                  <Badge key={tag} variant="outline" className="text-xs">{tag}</Badge>
                ))}
              </div>
            )}

            {/* Connected nodes */}
            {(incomingEdges.length > 0 || outgoingEdges.length > 0) && (
              <>
                <Separator />
                <div>
                  <h3 className="mb-2 text-sm font-medium text-muted-foreground">Connections</h3>
                  <div className="space-y-2">
                    {incomingEdges.map((e, i) => (
                      <div key={`in-${i}`} className="flex items-center gap-2 text-xs text-muted-foreground">
                        <span className="font-medium text-foreground">{getNodeLabel(e.source)}</span>
                        <span className="text-muted-foreground">&rarr;</span>
                        <span className="italic">{e.label || "connects to"}</span>
                        <span className="text-muted-foreground">&rarr;</span>
                        <span className="font-medium text-blue-400">this</span>
                      </div>
                    ))}
                    {outgoingEdges.map((e, i) => (
                      <div key={`out-${i}`} className="flex items-center gap-2 text-xs text-muted-foreground">
                        <span className="font-medium text-blue-400">this</span>
                        <span className="text-muted-foreground">&rarr;</span>
                        <span className="italic">{e.label || "connects to"}</span>
                        <span className="text-muted-foreground">&rarr;</span>
                        <span className="font-medium text-foreground">{getNodeLabel(e.target)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </div>
        </ScrollArea>
      </SheetContent>
    </Sheet>
  );
}
