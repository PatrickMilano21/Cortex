"use client";

import { useState, useEffect, useRef } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import type { Conversation } from "@/lib/types";
import { MessageSquare, Trash2, PlusCircle } from "lucide-react";

interface ConversationSidebarProps {
  conversations: Conversation[];
  activeId: number | null;
  onSelect: (id: number) => void;
  onDelete: (id: number) => void;
  onNew: () => void;
}

export function ConversationSidebar({
  conversations,
  activeId,
  onSelect,
  onDelete,
  onNew,
}: ConversationSidebarProps) {
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null);
  const resetTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Reset pending delete after 3 seconds
  useEffect(() => {
    if (pendingDeleteId !== null) {
      resetTimerRef.current = setTimeout(() => setPendingDeleteId(null), 3000);
      return () => {
        if (resetTimerRef.current) clearTimeout(resetTimerRef.current);
      };
    }
  }, [pendingDeleteId]);

  const handleDeleteClick = (id: number) => {
    if (pendingDeleteId === id) {
      setPendingDeleteId(null);
      onDelete(id);
    } else {
      setPendingDeleteId(id);
    }
  };

  return (
    <div className="hidden w-64 flex-col border-r md:flex">
      <div className="flex items-center justify-between border-b px-3 py-2">
        <span className="text-sm font-medium text-muted-foreground">Conversations</span>
        <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onNew}>
          <PlusCircle className="h-4 w-4" />
        </Button>
      </div>
      <ScrollArea className="flex-1">
        <div className="p-2 space-y-0.5">
          {conversations.length === 0 && (
            <p className="px-2 py-4 text-xs text-center text-muted-foreground">
              No conversations yet
            </p>
          )}
          {conversations.map((conv) => (
            <div
              key={conv.id}
              className={cn(
                "group flex items-center gap-2 rounded-md px-2 py-1.5 text-sm cursor-pointer transition-colors",
                activeId === conv.id
                  ? "bg-accent text-accent-foreground"
                  : "hover:bg-accent/50 text-foreground/70",
              )}
              onClick={() => onSelect(conv.id)}
            >
              <MessageSquare className="h-3.5 w-3.5 shrink-0" />
              <span className="flex-1 truncate">{conv.title || "Untitled"}</span>
              <span className="text-[10px] text-muted-foreground">{conv.message_count}</span>
              {pendingDeleteId === conv.id ? (
                <button
                  className="shrink-0 text-xs font-medium text-destructive hover:text-destructive/80 transition-colors"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleDeleteClick(conv.id);
                  }}
                >
                  Delete?
                </button>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-5 w-5 opacity-0 group-hover:opacity-100 transition-opacity"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleDeleteClick(conv.id);
                  }}
                >
                  <Trash2 className="h-3 w-3" />
                </Button>
              )}
            </div>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}
