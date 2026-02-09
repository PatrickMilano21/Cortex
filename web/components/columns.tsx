"use client";

import { ColumnDef } from "@tanstack/react-table";
import type { DigestItem } from "@/lib/types";
import { ScoreBadge } from "@/components/score-badge";
import { PriorityBadge } from "@/components/priority-badge";
import { TypeBadge } from "@/components/type-badge";
import { ArrowUpDown, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";

export const columns: ColumnDef<DigestItem>[] = [
  {
    accessorKey: "relevance_score",
    header: ({ column }) => (
      <Button variant="ghost" size="sm" className="-ml-3" onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}>
        Score
        <ArrowUpDown className="ml-1 h-3 w-3" />
      </Button>
    ),
    cell: ({ row }) => <ScoreBadge score={row.original.relevance_score} />,
    sortingFn: "basic",
  },
  {
    accessorKey: "novelty_score",
    header: ({ column }) => (
      <Button variant="ghost" size="sm" className="-ml-3" onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}>
        <Sparkles className="mr-1 h-3 w-3" />
        Novelty
        <ArrowUpDown className="ml-1 h-3 w-3" />
      </Button>
    ),
    cell: ({ row }) => {
      const score = row.original.novelty_score;
      if (!score) return <span className="text-xs text-muted-foreground">—</span>;
      return (
        <div className="flex items-center gap-1">
          <span className="tabular-nums text-sm">{score}</span>
          {score >= 7 && (
            <span className="rounded bg-amber-500/20 px-1 py-0.5 text-[10px] font-semibold text-amber-400">NEW</span>
          )}
        </div>
      );
    },
    sortingFn: "basic",
  },
  {
    accessorKey: "title",
    header: "Title",
    cell: ({ row }) => (
      <div className="max-w-sm">
        <p className="truncate font-medium">{row.original.title || "Untitled"}</p>
        <p className="truncate text-xs text-muted-foreground">{row.original.summary}</p>
      </div>
    ),
  },
  {
    accessorKey: "content_type",
    header: "Type",
    cell: ({ row }) => <TypeBadge type={row.original.content_type} />,
    filterFn: "equals",
  },
  {
    accessorKey: "relevance_priority",
    header: "Priority",
    cell: ({ row }) => <PriorityBadge priority={row.original.relevance_priority} />,
    filterFn: "equals",
  },
  {
    accessorKey: "relevance_domains",
    header: "Domains",
    cell: ({ row }) => (
      <div className="flex flex-wrap gap-1">
        {row.original.relevance_domains.map((d) => (
          <span key={d} className="rounded bg-secondary px-1.5 py-0.5 text-xs">{d}</span>
        ))}
      </div>
    ),
  },
  {
    accessorKey: "created_at",
    header: ({ column }) => (
      <Button variant="ghost" size="sm" className="-ml-3" onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}>
        Date
        <ArrowUpDown className="ml-1 h-3 w-3" />
      </Button>
    ),
    cell: ({ row }) => {
      const d = row.original.created_at;
      return d ? <span className="text-xs text-muted-foreground">{new Date(d).toLocaleDateString()}</span> : null;
    },
    sortingFn: "datetime",
  },
  {
    accessorKey: "cost",
    header: "Cost",
    cell: ({ row }) => (
      <span className="tabular-nums text-xs text-muted-foreground">${row.original.cost.toFixed(4)}</span>
    ),
  },
];
