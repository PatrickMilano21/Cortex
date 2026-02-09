"use client";

import { useSuggestions, useAcceptSuggestion } from "@/hooks/use-digest";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Sparkles, Check, X } from "lucide-react";
import { mutate } from "swr";
import { postJSON } from "@/lib/api";

export function EmergingTopics() {
  const { data, isLoading } = useSuggestions("suggested");
  const { trigger: accept, isMutating: isAccepting } = useAcceptSuggestion();

  const handleAccept = async (topic: string) => {
    try {
      await accept({ topic });
      mutate((key: string) => typeof key === "string" && key.startsWith("/api/suggestions"));
    } catch {
      // silently ignore
    }
  };

  const handleDismiss = async (topic: string) => {
    try {
      await postJSON(`/api/suggestions/${encodeURIComponent(topic)}/dismiss`, {});
      mutate((key: string) => typeof key === "string" && key.startsWith("/api/suggestions"));
    } catch {
      // silently ignore
    }
  };

  if (isLoading) return null;

  const suggestions = data?.suggestions ?? [];

  if (suggestions.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
        <Sparkles className="mx-auto mb-2 h-5 w-5 text-amber-400/50" />
        Process more items to discover emerging topics.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {suggestions.map((s) => (
        <div
          key={s.id}
          className="flex items-center justify-between rounded-lg border p-3"
        >
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-amber-400" />
            <span className="font-medium text-sm">{s.topic}</span>
            <Badge variant="secondary" className="text-xs">
              {s.item_count} item{s.item_count !== 1 ? "s" : ""}
            </Badge>
          </div>
          <div className="flex gap-1">
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 text-green-500 hover:text-green-400 hover:bg-green-500/10"
              onClick={() => handleAccept(s.topic)}
              disabled={isAccepting}
              title="Accept — add to profile interests"
            >
              <Check className="h-4 w-4" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 text-muted-foreground hover:text-destructive hover:bg-destructive/10"
              onClick={() => handleDismiss(s.topic)}
              title="Dismiss"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>
      ))}
    </div>
  );
}
