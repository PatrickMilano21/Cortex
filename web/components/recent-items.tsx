"use client";

import Link from "next/link";
import { useItems } from "@/hooks/use-digest";
import { ScoreBadge } from "@/components/score-badge";
import { PriorityBadge } from "@/components/priority-badge";
import { TypeBadge } from "@/components/type-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { ExternalLink } from "lucide-react";

export function RecentItems() {
  const { data, isLoading } = useItems({ limit: 10 });

  if (isLoading) {
    return (
      <div className="space-y-3">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="flex items-center gap-3 rounded-lg border p-3">
            <Skeleton className="h-5 w-12" />
            <Skeleton className="h-4 flex-1" />
            <Skeleton className="h-5 w-16" />
          </div>
        ))}
      </div>
    );
  }

  if (!data || data.count === 0) {
    return (
      <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
        No items yet.{" "}
        <Link href="/dashboard/upload" className="text-primary underline">
          Process your first URL
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {data.items.map((item) => (
        <Link
          key={item.id}
          href={`/dashboard/browse?selected=${item.id}`}
          className="flex items-center gap-3 rounded-lg border p-3 transition-colors hover:bg-muted/50"
        >
          <ScoreBadge score={item.relevance_score} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{item.title || "Untitled"}</p>
            <p className="truncate text-xs text-muted-foreground">{item.summary}</p>
          </div>
          <div className="hidden items-center gap-2 sm:flex">
            <TypeBadge type={item.content_type} />
            <PriorityBadge priority={item.relevance_priority} />
          </div>
          {item.url && (
            <ExternalLink className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          )}
        </Link>
      ))}
    </div>
  );
}
