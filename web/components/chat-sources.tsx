"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { ChatSource } from "@/lib/types";
import { ChevronDown, Database, User, MessageSquare, Brain } from "lucide-react";
import { cn } from "@/lib/utils";

interface ChatSourcesProps {
  sources: ChatSource[];
}

const typeIcons: Record<string, typeof Database> = {
  digest: Database,
  profile: User,
  conversation: MessageSquare,
  episodic: Brain,
};

const typeColors: Record<string, string> = {
  digest: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  profile: "bg-green-500/20 text-green-400 border-green-500/30",
  conversation: "bg-purple-500/20 text-purple-400 border-purple-500/30",
  episodic: "bg-amber-500/20 text-amber-400 border-amber-500/30",
};

export function ChatSources({ sources }: ChatSourcesProps) {
  const [expanded, setExpanded] = useState(false);

  if (sources.length === 0) return null;

  return (
    <div className="border-t px-4 py-2">
      <Button
        variant="ghost"
        size="sm"
        className="gap-1 text-xs text-muted-foreground"
        onClick={() => setExpanded(!expanded)}
      >
        <ChevronDown
          className={cn("h-3 w-3 transition-transform", expanded && "rotate-180")}
        />
        {sources.length} source{sources.length !== 1 ? "s" : ""} retrieved
      </Button>

      {expanded && (
        <div className="mt-2 space-y-1.5">
          {sources.map((source) => {
            const Icon = typeIcons[source.type] || Database;
            const color = typeColors[source.type] || "";
            return (
              <div
                key={source.index}
                className="flex items-start gap-2 rounded-md border bg-muted/30 p-2 text-xs"
              >
                <Badge className={cn("shrink-0 text-[10px]", color)}>
                  [{source.index}]
                </Badge>
                <Icon className="mt-0.5 h-3 w-3 shrink-0 text-muted-foreground" />
                <div className="min-w-0">
                  <span className="font-medium">{source.title}</span>
                  {source.snippet && (
                    <p className="mt-0.5 text-muted-foreground line-clamp-2">
                      {source.snippet}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
