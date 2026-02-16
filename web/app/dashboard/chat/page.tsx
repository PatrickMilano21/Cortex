"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useChatStream } from "@/hooks/use-chat";
import {
  useConversations,
  useConversationMessages,
  useDeleteConversation,
  useEndConversation,
} from "@/hooks/use-digest";
import { ChatMessageBubble } from "@/components/chat-message";
import { ChatInput } from "@/components/chat-input";
import { ChatSources } from "@/components/chat-sources";
import { ConversationSidebar } from "@/components/conversation-sidebar";
import { ModelToggle } from "@/components/model-toggle";
import { Button } from "@/components/ui/button";
import { API_BASE } from "@/lib/api";
import { PlusCircle, StopCircle, X } from "lucide-react";
import { toast } from "sonner";

export default function ChatPage() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const initialItemId = searchParams.get("item");
  const initialQuery = searchParams.get("q");

  const [conversationId, setConversationId] = useState<number | null>(null);
  const conversationIdRef = useRef<number | null>(null);
  const [model, setModel] = useState<"haiku" | "sonnet">("haiku");
  const scrollRef = useRef<HTMLDivElement>(null);
  const isNearBottomRef = useRef(true);

  const {
    messages,
    sources,
    isStreaming,
    error,
    streamingContent,
    sendMessage,
    setMessages,
    clearError,
    abort,
  } = useChatStream();

  const { data: conversations, mutate: mutateConversations } = useConversations();
  const { data: existingMessages } = useConversationMessages(conversationId);
  const { trigger: deleteConversation } = useDeleteConversation();
  const { trigger: endConversation } = useEndConversation();

  // Keep conversationId ref synced
  useEffect(() => {
    conversationIdRef.current = conversationId;
  }, [conversationId]);

  // Load existing messages when switching conversations (guard against streaming overwrites)
  useEffect(() => {
    if (existingMessages?.messages && !isStreaming) {
      setMessages(existingMessages.messages);
    }
  }, [existingMessages, setMessages, isStreaming]);

  // Scroll-lock: track if user is near bottom
  const handleScroll = useCallback(() => {
    if (!scrollRef.current) return;
    const el = scrollRef.current;
    const threshold = 100;
    isNearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < threshold;
  }, []);

  // Auto-scroll only when near bottom
  useEffect(() => {
    if (scrollRef.current && isNearBottomRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamingContent]);

  // Handle initial "Ask about this" from browse — with deep link context
  useEffect(() => {
    if (initialItemId && initialQuery) {
      // Fetch item title for context, then send enriched message
      fetch(`${API_BASE}/api/items/${initialItemId}`)
        .then((res) => (res.ok ? res.json() : null))
        .then((item) => {
          const prefix = item?.title ? `Regarding "${item.title}": ` : "";
          handleSend(`${prefix}${initialQuery}`);
        })
        .catch(() => {
          handleSend(initialQuery);
        });
      router.replace("/dashboard/chat");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSend = useCallback(
    async (message: string) => {
      clearError();
      const currentConvId = conversationIdRef.current;
      const newConvId = await sendMessage(message, currentConvId, model);
      if (newConvId && newConvId !== currentConvId) {
        setConversationId(newConvId);
        mutateConversations();
      }
    },
    [model, sendMessage, clearError, mutateConversations],
  );

  const handleNewConversation = useCallback(async () => {
    abort();
    // End current conversation if it has messages
    if (conversationId) {
      try {
        await endConversation({ id: conversationId });
      } catch {
        // ignore errors on end
      }
    }
    setConversationId(null);
    setMessages([]);
    mutateConversations();
  }, [conversationId, endConversation, setMessages, mutateConversations, abort]);

  const handleSelectConversation = useCallback(
    (id: number) => {
      abort();
      setMessages([]);
      setConversationId(id);
      // Sync model toggle with selected conversation
      const conv = conversations?.conversations?.find((c) => c.id === id);
      if (conv?.model === "sonnet" || conv?.model === "haiku") {
        setModel(conv.model);
      }
    },
    [abort, setMessages, conversations],
  );

  const handleDeleteConversation = useCallback(
    async (id: number) => {
      if (conversationId === id) {
        abort();
      }
      await deleteConversation({ id });
      if (conversationId === id) {
        setConversationId(null);
        setMessages([]);
      }
      mutateConversations();
      toast.info("Conversation deleted");
    },
    [conversationId, deleteConversation, setMessages, mutateConversations, abort],
  );

  return (
    <div className="flex h-[calc(100vh-3rem)] md:h-[calc(100vh-1.5rem)] -m-6 -mt-6 md:-mt-6">
      {/* Conversation sidebar */}
      <ConversationSidebar
        conversations={conversations?.conversations ?? []}
        activeId={conversationId}
        onSelect={handleSelectConversation}
        onDelete={handleDeleteConversation}
        onNew={handleNewConversation}
      />

      {/* Main chat area */}
      <div className="flex flex-1 flex-col">
        {/* Header */}
        <div className="flex items-center justify-between border-b px-4 py-2">
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={handleNewConversation}>
              <PlusCircle className="mr-1 h-4 w-4" />
              New
            </Button>
          </div>
          <ModelToggle model={model} onChange={setModel} />
        </div>

        {/* Messages */}
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className="flex-1 overflow-y-auto px-4 py-4 space-y-4"
        >
          {messages.length === 0 && !isStreaming && (
            <div className="flex h-full items-center justify-center">
              <div className="text-center text-muted-foreground">
                <p className="text-lg font-medium">Chat with your Digest</p>
                <p className="text-sm mt-1">
                  Ask questions about your content, profile, or anything else.
                </p>
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <ChatMessageBubble key={msg.id || `msg-${i}`} message={msg} />
          ))}

          {/* Thinking indicator (before first token) */}
          {isStreaming && !streamingContent && (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-muted-foreground" />
              Thinking...
            </div>
          )}

          {/* Streaming response */}
          {isStreaming && streamingContent && (
            <ChatMessageBubble
              message={{
                id: 0,
                conversation_id: conversationId ?? 0,
                role: "assistant",
                content: streamingContent,
                sources_used: [],
                model_used: model,
                cost_usd: 0,
                input_tokens: 0,
                output_tokens: 0,
                created_at: "",
              }}
              isStreaming
            />
          )}

          {/* Error with dismiss */}
          {error && (
            <div className="flex items-start justify-between rounded-md border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
              <span>{error}</span>
              <button
                onClick={clearError}
                className="ml-2 shrink-0 text-destructive hover:text-destructive/80"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>

        {/* Sources panel */}
        {sources.length > 0 && <ChatSources sources={sources} />}

        {/* Input + stop button */}
        <div className="border-t px-4 py-3">
          {isStreaming ? (
            <div className="flex justify-center">
              <Button variant="outline" size="sm" onClick={abort}>
                <StopCircle className="mr-1 h-4 w-4" />
                Stop generating
              </Button>
            </div>
          ) : (
            <ChatInput onSend={handleSend} disabled={isStreaming} />
          )}
        </div>
      </div>
    </div>
  );
}
