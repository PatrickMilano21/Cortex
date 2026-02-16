"use client";

import { useState, useCallback, useMemo, useEffect, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { ReactFlowProvider } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useGenerateDiagram, useRefineQuestion } from "@/hooks/use-digest";
import { ExplorerFlow } from "@/components/explorer-flow";
import { ExplorerDetailPanel } from "@/components/explorer-detail-panel";
import { ChatSources } from "@/components/chat-sources";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Loader2, Network, Sparkles, ArrowRight, RotateCcw } from "lucide-react";
import { layoutDiagram } from "@/lib/dagre-layout";
import type { ExplorerResponse, ExplorerNode, ExplorerRefinement } from "@/lib/types";

export default function ExplorerPage() {
  const searchParams = useSearchParams();
  const initialQ = searchParams.get("q") || "";
  const [question, setQuestion] = useState(initialQ);
  const [refinements, setRefinements] = useState<ExplorerRefinement[] | null>(null);
  const [diagram, setDiagram] = useState<ExplorerResponse | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const { trigger: generateDiagram, isMutating: isGenerating } = useGenerateDiagram();
  const { trigger: refineQuestion, isMutating: isRefining } = useRefineQuestion();
  const autoTriggered = useRef(false);

  const isBusy = isGenerating || isRefining;

  const handleRefine = useCallback(async () => {
    if (!question.trim() || question.trim().length < 3) return;
    setRefinements(null);
    setDiagram(null);
    setSelectedNodeId(null);
    try {
      const result = await refineQuestion({ question: question.trim() });
      setRefinements(result.refinements);
    } catch {
      setRefinements(null);
    }
  }, [question, refineQuestion]);

  const handleGenerate = useCallback(async (q: string) => {
    if (!q.trim() || q.trim().length < 5) return;
    setRefinements(null);
    setSelectedNodeId(null);
    try {
      const result = await generateDiagram({ question: q.trim() });
      setDiagram(result);
    } catch {
      setDiagram(null);
    }
  }, [generateDiagram]);

  const handlePickRefinement = useCallback((q: string) => {
    setQuestion(q);
    handleGenerate(q);
  }, [handleGenerate]);

  const handleReset = useCallback(() => {
    setQuestion("");
    setRefinements(null);
    setDiagram(null);
    setSelectedNodeId(null);
  }, []);

  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleRefine();
      }
    },
    [handleRefine]
  );

  // Auto-trigger from ?q= parameter
  useEffect(() => {
    if (initialQ && !autoTriggered.current) {
      autoTriggered.current = true;
      handleRefine();
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const { nodes: layoutNodes, edges: layoutEdges } = useMemo(() => {
    if (!diagram) return { nodes: [], edges: [] };
    return layoutDiagram(diagram.nodes, diagram.edges);
  }, [diagram]);

  const selectedNode: ExplorerNode | null = useMemo(
    () => diagram?.nodes.find((n) => n.id === selectedNodeId) ?? null,
    [diagram, selectedNodeId]
  );

  // Break out of the dashboard container for full-width canvas
  return (
    <div className="-m-6 md:-mt-6 -mt-16 flex flex-col h-screen">
      {/* Compact header bar — input + controls in one row */}
      <div className="border-b bg-background/80 backdrop-blur-sm px-6 py-3 flex items-center gap-3 shrink-0">
        <Network className="h-5 w-5 text-muted-foreground shrink-0" />
        <Input
          placeholder="How does the pipeline process a URL?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isBusy}
          className="flex-1 max-w-2xl"
        />
        <Button
          onClick={handleRefine}
          disabled={isBusy || question.trim().length < 3}
          variant="default"
          size="sm"
        >
          {isRefining ? (
            <>
              <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
              Refining...
            </>
          ) : (
            "Explore"
          )}
        </Button>
        {diagram && (
          <Button variant="ghost" size="sm" onClick={handleReset} className="text-muted-foreground">
            <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
            New
          </Button>
        )}
      </div>

      {/* Diagram title bar (only when diagram is loaded) */}
      {diagram && (
        <div className="border-b px-6 py-2.5 bg-card/50 shrink-0">
          <h1 className="text-sm font-semibold">{diagram.title}</h1>
          <p className="text-xs text-muted-foreground mt-0.5 line-clamp-1">{diagram.description}</p>
        </div>
      )}

      {/* Refinement cards */}
      {refinements && refinements.length > 0 && !diagram && !isGenerating && (
        <div className="border-b px-6 py-4 space-y-3 shrink-0">
          <p className="text-sm text-muted-foreground flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5" />
            Pick a focus for your diagram:
          </p>
          <div className="grid gap-2 max-w-3xl">
            {refinements.map((r, i) => (
              <button
                key={i}
                onClick={() => handlePickRefinement(r.question)}
                className="flex items-start gap-3 rounded-lg border border-border bg-card/50 px-4 py-3 text-left transition-colors hover:bg-card hover:border-ring group"
              >
                <span className="mt-0.5 text-xs font-medium text-muted-foreground bg-muted rounded px-1.5 py-0.5 shrink-0">
                  {r.scope}
                </span>
                <span className="text-sm flex-1">{r.question}</span>
                <ArrowRight className="mt-0.5 h-4 w-4 text-muted-foreground opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
              </button>
            ))}
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="text-xs text-muted-foreground"
            onClick={() => handleGenerate(question)}
          >
            Skip — generate with original question
          </Button>
        </div>
      )}

      {/* Canvas — takes all remaining space */}
      <div className="flex-1 relative min-h-0">
        {isGenerating ? (
          <div className="flex h-full items-center justify-center">
            <div className="text-center space-y-3">
              <Loader2 className="h-8 w-8 animate-spin text-muted-foreground mx-auto" />
              <p className="text-sm text-muted-foreground">Building diagram...</p>
            </div>
          </div>
        ) : diagram ? (
          <ReactFlowProvider>
            <ExplorerFlow
              nodes={layoutNodes}
              edges={layoutEdges}
              onNodeClick={setSelectedNodeId}
            />
          </ReactFlowProvider>
        ) : !refinements ? (
          <div className="flex h-full items-center justify-center">
            <div className="text-center space-y-2 max-w-md">
              <Network className="h-12 w-12 text-muted-foreground/30 mx-auto" />
              <p className="text-sm text-muted-foreground">
                Type a question above to generate a flow diagram. Try:
              </p>
              <div className="space-y-1 text-xs text-muted-foreground/70">
                <p>&ldquo;How does the agent pipeline work?&rdquo;</p>
                <p>&ldquo;How does relevance scoring work?&rdquo;</p>
                <p>&ldquo;How does chat memory work?&rdquo;</p>
              </div>
            </div>
          </div>
        ) : null}
      </div>

      {/* Footer: sources + cost — compact */}
      {diagram && (
        <div className="border-t bg-card/30 shrink-0">
          {diagram.sources_used.length > 0 && (
            <ChatSources sources={diagram.sources_used} />
          )}
          <div className="px-6 py-1.5 text-xs text-muted-foreground flex items-center gap-4">
            <span>${diagram.cost_usd.toFixed(4)}</span>
            <span>{(diagram.input_tokens + diagram.output_tokens).toLocaleString()} tokens</span>
            <span>{diagram.nodes.length} nodes</span>
          </div>
        </div>
      )}

      {/* Detail panel */}
      <ExplorerDetailPanel
        node={selectedNode}
        edges={diagram?.edges ?? []}
        nodes={diagram?.nodes ?? []}
        open={!!selectedNode}
        onClose={() => setSelectedNodeId(null)}
      />
    </div>
  );
}
