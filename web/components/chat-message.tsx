"use client";

import ReactMarkdown from "react-markdown";
import { cn } from "@/lib/utils";
import type { ChatMessage } from "@/lib/types";
import { User, Bot } from "lucide-react";

interface ChatMessageBubbleProps {
  message: ChatMessage;
  isStreaming?: boolean;
}

export function ChatMessageBubble({ message, isStreaming }: ChatMessageBubbleProps) {
  const isUser = message.role === "user";

  return (
    <div className={cn("flex gap-3", isUser ? "justify-end" : "justify-start")}>
      {!isUser && (
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border bg-muted">
          <Bot className="h-4 w-4" />
        </div>
      )}

      <div
        className={cn(
          "max-w-[80%] rounded-lg px-4 py-2.5 text-sm",
          isUser
            ? "bg-primary text-primary-foreground"
            : "bg-muted",
        )}
      >
        <div className="break-words leading-relaxed">
          {isUser ? (
            <span className="whitespace-pre-wrap">{message.content}</span>
          ) : (
            <div className="prose prose-invert prose-sm max-w-none">
              <ReactMarkdown>{message.content}</ReactMarkdown>
            </div>
          )}
          {isStreaming && (
            <span className="inline-block h-4 w-1 animate-pulse bg-current ml-0.5" />
          )}
        </div>

        {/* Cost info for assistant messages */}
        {!isUser && message.cost_usd > 0 && (
          <div className="mt-1.5 text-xs text-muted-foreground">
            {message.model_used} · ${message.cost_usd.toFixed(4)} ·{" "}
            {message.input_tokens + message.output_tokens} tokens
          </div>
        )}
      </div>

      {isUser && (
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border bg-primary/10">
          <User className="h-4 w-4" />
        </div>
      )}
    </div>
  );
}
