"use client";

import { useState } from "react";
import { useAgentSuggestions } from "@/hooks/use-digest";
import { AgentSuggestionCard } from "@/components/agent-suggestion-card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { Bot } from "lucide-react";

const STATUS_TABS = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "executed", label: "Executed" },
  { value: "rejected", label: "Rejected" },
];

export default function AgentPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const { data, isLoading, mutate } = useAgentSuggestions(
    statusFilter || undefined,
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Agent 2</h1>
        <p className="text-muted-foreground">
          Review and manage implementation suggestions generated from your digest items.
        </p>
      </div>

      <Tabs value={statusFilter} onValueChange={setStatusFilter}>
        <TabsList>
          {STATUS_TABS.map((tab) => (
            <TabsTrigger key={tab.value} value={tab.value}>
              {tab.label}
              {data && tab.value === "" && (
                <span className="ml-1.5 text-xs text-muted-foreground">
                  ({data.count})
                </span>
              )}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      {isLoading && (
        <div className="space-y-4">
          {[...Array(3)].map((_, i) => (
            <Skeleton key={i} className="h-48 w-full rounded-lg" />
          ))}
        </div>
      )}

      {!isLoading && data && data.suggestions.length === 0 && (
        <div className="flex flex-col items-center justify-center py-16 text-center">
          <Bot className="h-12 w-12 text-muted-foreground/50 mb-4" />
          <h2 className="text-lg font-medium">No suggestions yet</h2>
          <p className="text-sm text-muted-foreground mt-1 max-w-sm">
            Send items to Agent 2 from the Browse or Upload pages to generate actionable suggestions.
          </p>
        </div>
      )}

      {!isLoading && data && data.suggestions.length > 0 && (
        <div className="space-y-4">
          {data.suggestions.map((suggestion) => (
            <AgentSuggestionCard
              key={suggestion.id}
              suggestion={suggestion}
              onMutated={() => mutate()}
            />
          ))}
        </div>
      )}
    </div>
  );
}
