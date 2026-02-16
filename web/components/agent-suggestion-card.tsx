"use client";

import { useState } from "react";
import {
  useApproveAgentSuggestion,
  useRejectAgentSuggestion,
  useExecuteAgentSuggestion,
  useEditAgentSuggestion,
} from "@/hooks/use-digest";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import {
  Collapsible, CollapsibleContent, CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  Check, X, Play, Pencil, ChevronDown, ExternalLink, Loader2, FileText, MessageSquare,
} from "lucide-react";
import { toast } from "sonner";
import type { AgentSuggestion } from "@/lib/types";

interface AgentSuggestionCardProps {
  suggestion: AgentSuggestion;
  onMutated: () => void;
}

const confidenceColor: Record<string, string> = {
  high: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  medium: "bg-amber-500/20 text-amber-400 border-amber-500/30",
  low: "bg-red-500/20 text-red-400 border-red-500/30",
};

const statusColor: Record<string, string> = {
  pending: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  approved: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  executed: "bg-purple-500/20 text-purple-400 border-purple-500/30",
  rejected: "bg-red-500/20 text-red-400 border-red-500/30",
};

export function AgentSuggestionCard({ suggestion, onMutated }: AgentSuggestionCardProps) {
  const { trigger: approve, isMutating: isApproving } = useApproveAgentSuggestion();
  const { trigger: reject, isMutating: isRejecting } = useRejectAgentSuggestion();
  const { trigger: execute, isMutating: isExecuting } = useExecuteAgentSuggestion();
  const { trigger: edit, isMutating: isEditing } = useEditAgentSuggestion();

  const [contentOpen, setContentOpen] = useState(false);
  const [editMode, setEditMode] = useState(false);
  const [editedContent, setEditedContent] = useState(suggestion.proposed_content);
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectInput, setShowRejectInput] = useState(false);
  const [executeResult, setExecuteResult] = useState<string | null>(null);

  const isBusy = isApproving || isRejecting || isExecuting || isEditing;

  const handleApprove = async () => {
    await approve({ id: suggestion.id });
    toast.success("Suggestion approved");
    onMutated();
  };

  const handleReject = async () => {
    await reject({ id: suggestion.id, reason: rejectReason || undefined });
    setShowRejectInput(false);
    toast.info("Suggestion rejected");
    onMutated();
  };

  const handleExecute = async () => {
    try {
      const res = await execute({ id: suggestion.id });
      if (res) {
        setExecuteResult(`${res.action} at ${res.staging_path}`);
        toast.success(`Executed: ${res.action}`);
      }
      onMutated();
    } catch (err) {
      const msg = (err as Error).message;
      setExecuteResult(`Error: ${msg}`);
      toast.error(`Execute failed: ${msg}`);
    }
  };

  const handleSaveEdit = async () => {
    await edit({ id: suggestion.id, proposed_content: editedContent });
    setEditMode(false);
    toast.success("Content updated");
    onMutated();
  };

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <CardTitle className="text-base leading-tight">{suggestion.title}</CardTitle>
          <Badge className={statusColor[suggestion.status] || ""}>
            {suggestion.status}
          </Badge>
        </div>
        <p className="text-sm text-muted-foreground">{suggestion.description}</p>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* Badges */}
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="secondary">{suggestion.domain}</Badge>
          <Badge variant="outline">{suggestion.suggestion_type}</Badge>
          <Badge className={confidenceColor[suggestion.confidence] || ""}>
            {suggestion.confidence}
          </Badge>
        </div>

        {/* Source item */}
        {suggestion.source_title && (
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <ExternalLink className="h-3 w-3" />
            Source: {suggestion.source_title}
          </div>
        )}

        {/* User instructions */}
        {suggestion.user_instructions && (
          <div className="flex items-start gap-1.5 text-xs">
            <MessageSquare className="h-3 w-3 mt-0.5 shrink-0 text-blue-400" />
            <span className="text-muted-foreground">Instructions: {suggestion.user_instructions}</span>
          </div>
        )}

        {/* Target path */}
        {suggestion.target_path && (
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <FileText className="h-3 w-3" />
            {suggestion.target_path}
          </div>
        )}

        {/* Evidence */}
        {suggestion.evidence && (
          <p className="text-xs text-muted-foreground italic">{suggestion.evidence}</p>
        )}

        {/* Proposed content — collapsible */}
        {suggestion.proposed_content && (
          <Collapsible open={contentOpen} onOpenChange={setContentOpen}>
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm" className="gap-1 text-muted-foreground px-0">
                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${contentOpen ? "rotate-180" : ""}`} />
                Proposed Content
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent>
              {editMode ? (
                <div className="space-y-2 mt-2">
                  <Textarea
                    value={editedContent}
                    onChange={(e) => setEditedContent(e.target.value)}
                    rows={8}
                    className="font-mono text-xs"
                  />
                  <div className="flex gap-2">
                    <Button size="sm" onClick={handleSaveEdit} disabled={isEditing}>
                      {isEditing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save"}
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => { setEditMode(false); setEditedContent(suggestion.proposed_content); }}>
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : (
                <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-md border bg-muted/30 p-3 text-xs">
                  {suggestion.proposed_content}
                </pre>
              )}
            </CollapsibleContent>
          </Collapsible>
        )}

        {/* Execute result */}
        {executeResult && (
          <p className="text-xs text-emerald-400">{executeResult}</p>
        )}

        {/* Executed metadata */}
        {suggestion.status === "executed" && suggestion.executed_at && (
          <p className="text-xs text-muted-foreground">
            Executed: {new Date(suggestion.executed_at).toLocaleString()}
          </p>
        )}

        {/* Rejected metadata */}
        {suggestion.status === "rejected" && suggestion.user_reason && (
          <p className="text-xs text-muted-foreground">
            Reason: {suggestion.user_reason}
          </p>
        )}

        {/* Action buttons */}
        <div className="flex flex-wrap gap-2 pt-1">
          {suggestion.status === "pending" && (
            <>
              <Button size="sm" onClick={handleApprove} disabled={isBusy}>
                {isApproving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                Approve
              </Button>
              <Button size="sm" variant="outline" onClick={() => setShowRejectInput(!showRejectInput)} disabled={isBusy}>
                <X className="h-3.5 w-3.5" />
                Reject
              </Button>
              <Button size="sm" variant="outline" onClick={() => { setEditMode(true); setContentOpen(true); }} disabled={isBusy}>
                <Pencil className="h-3.5 w-3.5" />
                Edit
              </Button>
            </>
          )}

          {suggestion.status === "approved" && (
            <>
              <Button size="sm" onClick={handleExecute} disabled={isBusy}>
                {isExecuting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                Execute
              </Button>
              <Button size="sm" variant="outline" onClick={() => setShowRejectInput(!showRejectInput)} disabled={isBusy}>
                <X className="h-3.5 w-3.5" />
                Reject
              </Button>
            </>
          )}
        </div>

        {/* Reject reason input */}
        {showRejectInput && (
          <div className="flex gap-2 items-end">
            <div className="flex-1">
              <Textarea
                placeholder="Reason (optional)"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                rows={2}
                className="text-sm"
              />
            </div>
            <Button size="sm" variant="destructive" onClick={handleReject} disabled={isRejecting}>
              {isRejecting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Confirm"}
            </Button>
          </div>
        )}

        {/* Timestamps */}
        <div className="text-xs text-muted-foreground">
          {suggestion.created_at && <span>Created: {new Date(suggestion.created_at).toLocaleString()}</span>}
          {suggestion.decided_at && <span className="ml-3">Decided: {new Date(suggestion.decided_at).toLocaleString()}</span>}
        </div>
      </CardContent>
    </Card>
  );
}
