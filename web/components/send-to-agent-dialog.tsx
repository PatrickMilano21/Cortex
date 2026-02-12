"use client";

import { useState } from "react";
import { useSendToAgent } from "@/hooks/use-digest";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Bot, Loader2, CheckCircle2, AlertCircle, ArrowRight } from "lucide-react";
import type { AgentSuggestResponse } from "@/lib/types";

interface SendToAgentDialogProps {
  itemId: number;
  itemTitle: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function SendToAgentDialog({ itemId, itemTitle, open, onOpenChange }: SendToAgentDialogProps) {
  const [instructions, setInstructions] = useState("");
  const { trigger, isMutating } = useSendToAgent();
  const [result, setResult] = useState<AgentSuggestResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSend = async () => {
    setError(null);
    setResult(null);
    try {
      const res = await trigger({
        item_id: itemId,
        instructions: instructions.trim() || undefined,
      });
      if (res) setResult(res);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleClose = () => {
    setInstructions("");
    setResult(null);
    setError(null);
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Bot className="h-5 w-5" />
            Send to Agent 2
          </DialogTitle>
          <DialogDescription>
            Generate an actionable suggestion for &ldquo;{itemTitle}&rdquo;
          </DialogDescription>
        </DialogHeader>

        {!result && !error && (
          <>
            <div className="space-y-2">
              <label htmlFor="instructions" className="text-sm font-medium">
                Instructions (optional)
              </label>
              <Textarea
                id="instructions"
                placeholder="e.g., Focus on trading implications, Create a note for the engineering folder..."
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                rows={3}
                disabled={isMutating}
              />
              <p className="text-xs text-muted-foreground">
                Guide the agent on what kind of suggestion to generate.
              </p>
            </div>

            <DialogFooter>
              <Button variant="outline" onClick={handleClose} disabled={isMutating}>
                Cancel
              </Button>
              <Button onClick={handleSend} disabled={isMutating}>
                {isMutating ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Generating...
                  </>
                ) : (
                  <>
                    <Bot className="h-4 w-4" />
                    Generate Suggestion
                  </>
                )}
              </Button>
            </DialogFooter>
          </>
        )}

        {error && (
          <div className="space-y-3">
            <div className="flex items-start gap-2 rounded-md border border-destructive/50 bg-destructive/5 p-3">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0 text-destructive-foreground" />
              <p className="text-sm">{error}</p>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={handleClose}>Close</Button>
            </DialogFooter>
          </div>
        )}

        {result && (
          <div className="space-y-3">
            {result.status === "created" && result.suggestion && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  <span className="text-sm font-medium">Suggestion created</span>
                </div>
                <div className="rounded-md border p-3 space-y-2">
                  <p className="font-medium text-sm">{result.suggestion.title}</p>
                  <p className="text-sm text-muted-foreground">{result.suggestion.description}</p>
                  <div className="flex gap-1.5">
                    <Badge variant="secondary">{result.suggestion.domain}</Badge>
                    <Badge variant="outline">{result.suggestion.suggestion_type}</Badge>
                    <Badge variant="outline">{result.suggestion.confidence}</Badge>
                  </div>
                </div>
                <DialogFooter>
                  <Button variant="outline" onClick={handleClose}>Close</Button>
                  <Button onClick={() => { handleClose(); window.location.href = "/dashboard/agent"; }}>
                    <ArrowRight className="h-4 w-4" />
                    View in Agent
                  </Button>
                </DialogFooter>
              </div>
            )}

            {result.status === "existing" && result.suggestion && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 text-amber-400" />
                  <span className="text-sm font-medium">Pending suggestion already exists</span>
                </div>
                <div className="rounded-md border p-3 space-y-2">
                  <p className="font-medium text-sm">{result.suggestion.title}</p>
                  <p className="text-sm text-muted-foreground">{result.suggestion.description}</p>
                </div>
                <DialogFooter>
                  <Button variant="outline" onClick={handleClose}>Close</Button>
                  <Button onClick={() => { handleClose(); window.location.href = "/dashboard/agent"; }}>
                    <ArrowRight className="h-4 w-4" />
                    View in Agent
                  </Button>
                </DialogFooter>
              </div>
            )}

            {result.status === "skipped" && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 text-muted-foreground" />
                  <span className="text-sm font-medium">No suggestion generated</span>
                </div>
                <p className="text-sm text-muted-foreground">
                  {result.skip_reason || "The agent determined no action is warranted for this item."}
                </p>
                <DialogFooter>
                  <Button variant="outline" onClick={handleClose}>Close</Button>
                </DialogFooter>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
