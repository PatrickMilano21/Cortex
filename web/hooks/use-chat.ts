"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import type { ChatMessage, ChatSource, ChatSSEEvent } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface UseChatStreamReturn {
  messages: ChatMessage[];
  sources: ChatSource[];
  isStreaming: boolean;
  error: string | null;
  streamingContent: string;
  sendMessage: (
    message: string,
    conversationId: number | null,
    model?: string,
  ) => Promise<number | null>;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  clearError: () => void;
  abort: () => void;
}

export function useChatStream(): UseChatStreamReturn {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sources, setSources] = useState<ChatSource[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [streamingContent, setStreamingContent] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const clearError = useCallback(() => setError(null), []);

  const abort = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setIsStreaming(false);
    setStreamingContent("");
    setSources([]);
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const sendMessage = useCallback(
    async (
      message: string,
      conversationId: number | null,
      model: string = "haiku",
    ): Promise<number | null> => {
      setError(null);
      setIsStreaming(true);
      setStreamingContent("");
      setSources([]);

      // Add user message to local state immediately
      const userMsg: ChatMessage = {
        id: 0,
        conversation_id: conversationId ?? 0,
        role: "user",
        content: message,
        sources_used: [],
        model_used: "",
        cost_usd: 0,
        input_tokens: 0,
        output_tokens: 0,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg]);

      // Abort previous stream if still running
      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;

      let newConversationId: number | null = conversationId;
      let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;

      try {
        const res = await fetch(`${API_BASE}/api/chat/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            conversation_id: conversationId,
            message,
            model,
          }),
          signal: controller.signal,
        });

        if (!res.ok) {
          const body = await res.json().catch(() => ({ detail: res.statusText }));
          throw new Error(body.detail || `API error ${res.status}`);
        }

        // Read conversation ID from header
        const convIdHeader = res.headers.get("X-Conversation-Id");
        if (convIdHeader) {
          newConversationId = parseInt(convIdHeader, 10);
        }

        reader = res.body?.getReader();
        if (!reader) throw new Error("No response body");

        const decoder = new TextDecoder();
        let buffer = "";
        let accumulated = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (const line of lines) {
            if (line.startsWith("data: ")) {
              try {
                const event: ChatSSEEvent = JSON.parse(line.slice(6));

                if (event.type === "sources" && event.sources) {
                  setSources(event.sources);
                } else if (event.type === "text" && event.content) {
                  accumulated += event.content;
                  setStreamingContent(accumulated);
                } else if (event.type === "done" && event.message) {
                  // Replace streaming content with final message
                  setStreamingContent("");
                  setMessages((prev) => [
                    ...prev,
                    {
                      ...event.message!,
                      conversation_id: newConversationId ?? 0,
                    },
                  ]);
                } else if (event.type === "error") {
                  setError(event.error || "Unknown error");
                }
              } catch {
                // skip malformed SSE lines
              }
            }
          }
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setError((err as Error).message || "Connection error");
        }
      } finally {
        reader?.releaseLock();
        setIsStreaming(false);
        setStreamingContent("");
        abortRef.current = null;
      }

      return newConversationId;
    },
    [],
  );

  return {
    messages,
    sources,
    isStreaming,
    error,
    streamingContent,
    sendMessage,
    setMessages,
    clearError,
    abort,
  };
}
