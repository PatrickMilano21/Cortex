"use client";

import { useState } from "react";
import { useItem, useDeleteItem } from "@/hooks/use-digest";
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from "@/components/ui/sheet";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import {
  Collapsible, CollapsibleContent, CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ScoreBadge } from "@/components/score-badge";
import { PriorityBadge } from "@/components/priority-badge";
import { TypeBadge } from "@/components/type-badge";
import { SendToAgentDialog } from "@/components/send-to-agent-dialog";
import { ExternalLink, Trash2, ChevronDown, Sparkles, Bot, MessageSquare, Network } from "lucide-react";
import { useRouter } from "next/navigation";

interface ItemDetailPanelProps {
  itemId: number | null;
  open: boolean;
  onClose: () => void;
  onDeleted: () => void;
}

export function ItemDetailPanel({ itemId, open, onClose, onDeleted }: ItemDetailPanelProps) {
  const router = useRouter();
  const { data: item, isLoading } = useItem(itemId);
  const { trigger: deleteItem, isMutating: isDeleting } = useDeleteItem();
  const [textOpen, setTextOpen] = useState(false);
  const [agentDialogOpen, setAgentDialogOpen] = useState(false);

  const handleDelete = async () => {
    if (!itemId) return;
    await deleteItem({ id: itemId });
    onDeleted();
  };

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-lg overflow-hidden p-0">
        <ScrollArea className="h-full">
          <div className="p-6 space-y-6">
            {isLoading || !item ? (
              <div className="space-y-4">
                <SheetHeader>
                  <SheetTitle className="text-left">Loading...</SheetTitle>
                  <SheetDescription className="text-left sr-only">Item detail</SheetDescription>
                </SheetHeader>
                <Skeleton className="h-6 w-3/4" />
                <Skeleton className="h-4 w-1/2" />
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-2/3" />
              </div>
            ) : (
              <>
                <SheetHeader>
                  <SheetTitle className="text-left leading-tight">
                    {item.title || "Untitled"}
                  </SheetTitle>
                  <SheetDescription className="text-left">
                    {item.url && (
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        Open source <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </SheetDescription>
                </SheetHeader>

                {/* Metadata badges */}
                <div className="flex flex-wrap items-center gap-2">
                  <ScoreBadge score={item.relevance_score} />
                  <PriorityBadge priority={item.relevance_priority} />
                  <TypeBadge type={item.content_type} />
                  {item.relevance_domains.map((d) => (
                    <Badge key={d} variant="secondary">{d}</Badge>
                  ))}
                </div>

                {/* Relevance reason */}
                {item.relevance_reason && (
                  <div>
                    <h3 className="mb-1 text-sm font-medium text-muted-foreground">Why This Matters</h3>
                    <p className="text-sm">{item.relevance_reason}</p>
                  </div>
                )}

                <Separator />

                {/* Summary */}
                <div>
                  <h3 className="mb-2 text-sm font-medium text-muted-foreground">Summary</h3>
                  <p className="text-sm leading-relaxed">{item.summary}</p>
                </div>

                {/* Key Takeaways */}
                {item.takeaways.length > 0 && (
                  <div>
                    <h3 className="mb-2 text-sm font-medium text-muted-foreground">Key Takeaways</h3>
                    <ul className="list-disc space-y-1 pl-4 text-sm">
                      {item.takeaways.map((t, i) => (
                        <li key={i}>{t}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Tags */}
                {item.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {item.tags.map((tag) => (
                      <Badge key={tag} variant="outline" className="text-xs">{tag}</Badge>
                    ))}
                  </div>
                )}

                {/* Project Connections */}
                {item.project_connections.length > 0 && (
                  <>
                    <Separator />
                    <div>
                      <h3 className="mb-2 text-sm font-medium text-muted-foreground">Project Connections</h3>
                      <div className="space-y-2">
                        {item.project_connections.map((conn, i) => (
                          <div key={i} className="rounded-md border p-2 text-sm">
                            <span className="font-medium">{conn.project}</span>
                            <p className="text-xs text-muted-foreground">{conn.suggestion}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  </>
                )}

                {/* Trend Signal */}
                {item.trend_signal && (
                  <div>
                    <h3 className="mb-1 text-sm font-medium text-muted-foreground">Trend Signal</h3>
                    <p className="text-sm">{item.trend_signal}</p>
                  </div>
                )}

                {/* Novelty */}
                {item.novelty_score > 0 && (
                  <div>
                    <h3 className="mb-2 text-sm font-medium text-muted-foreground flex items-center gap-1">
                      <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                      Novelty — {item.novelty_score}/10
                    </h3>
                    {item.new_topics.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mb-2">
                        {item.new_topics.map((topic) => (
                          <Badge key={topic} className="bg-amber-500/20 text-amber-400 border-amber-500/30 text-xs">
                            {topic}
                          </Badge>
                        ))}
                      </div>
                    )}
                    {item.novelty_reason && (
                      <p className="text-sm text-muted-foreground">{item.novelty_reason}</p>
                    )}
                  </div>
                )}

                <Separator />

                {/* Extracted text - collapsible */}
                {item.extracted_text && (
                  <Collapsible open={textOpen} onOpenChange={setTextOpen}>
                    <CollapsibleTrigger asChild>
                      <Button variant="ghost" size="sm" className="gap-1 text-muted-foreground">
                        <ChevronDown className={`h-4 w-4 transition-transform ${textOpen ? "rotate-180" : ""}`} />
                        Extracted Text ({(item.extracted_text.length / 1000).toFixed(1)}k chars)
                      </Button>
                    </CollapsibleTrigger>
                    <CollapsibleContent>
                      <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-md border bg-muted/30 p-3 text-xs">
                        {item.extracted_text}
                      </pre>
                    </CollapsibleContent>
                  </Collapsible>
                )}

                {/* Meta info */}
                <div className="text-xs text-muted-foreground space-y-1">
                  {item.created_at && <p>Processed: {new Date(item.created_at).toLocaleString()}</p>}
                  <p>Cost: ${item.cost.toFixed(4)} ({item.input_tokens.toLocaleString()} in / {item.output_tokens.toLocaleString()} out)</p>
                  {item.source_file && <p>Source: {item.source_file}</p>}
                </div>

                <Separator />

                {/* Actions */}
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1"
                    onClick={() => {
                      const query = `Tell me about "${item.title}" — what are the key insights and how does it connect to my work?`;
                      router.push(`/dashboard/chat?item=${itemId}&q=${encodeURIComponent(query)}`);
                      onClose();
                    }}
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    Ask about this
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1"
                    onClick={() => {
                      const query = `How does "${item.title}" relate to my system architecture?`;
                      router.push(`/dashboard/explorer?q=${encodeURIComponent(query)}`);
                      onClose();
                    }}
                  >
                    <Network className="h-3.5 w-3.5" />
                    Explore this
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="gap-1"
                    onClick={() => setAgentDialogOpen(true)}
                  >
                    <Bot className="h-3.5 w-3.5" />
                    Send to Agent 2
                  </Button>
                </div>

                {itemId && (
                  <SendToAgentDialog
                    itemId={itemId}
                    itemTitle={item.title || "Untitled"}
                    open={agentDialogOpen}
                    onOpenChange={setAgentDialogOpen}
                  />
                )}

                <Separator />

                {/* Delete */}
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button variant="destructive" size="sm" className="gap-1">
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete Item
                    </Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Delete this item?</AlertDialogTitle>
                      <AlertDialogDescription>
                        This will permanently remove &quot;{item.title}&quot; from the database.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancel</AlertDialogCancel>
                      <AlertDialogAction onClick={handleDelete} disabled={isDeleting}>
                        {isDeleting ? "Deleting..." : "Delete"}
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </>
            )}
          </div>
        </ScrollArea>
      </SheetContent>
    </Sheet>
  );
}
