"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useStats } from "@/hooks/use-digest";
import { FileText, Star, DollarSign, Zap } from "lucide-react";

export function StatsCards() {
  const { data, error, isLoading } = useStats();

  if (error) {
    return (
      <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-sm text-destructive-foreground">
        Could not load stats. Is the API running on localhost:8000?
      </div>
    );
  }

  if (isLoading || !data) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Card key={i}>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-4 w-4" />
            </CardHeader>
            <CardContent>
              <Skeleton className="h-7 w-16" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  const cards = [
    { title: "Total Items", value: data.total, icon: FileText, sub: `${data.unscored} unscored` },
    { title: "Must-Reads", value: data.must_reads, icon: Star, sub: `${data.mid_score} notable` },
    { title: "Total Cost", value: `$${data.total_cost.toFixed(4)}`, icon: DollarSign, sub: `${(data.total_input_tokens + data.total_output_tokens).toLocaleString()} tokens` },
    { title: "Avg Score", value: data.total > 0 ? ((data.must_reads * 9 + data.mid_score * 6 + data.low_score * 2.5) / Math.max(data.total - data.unscored, 1)).toFixed(1) : "N/A", icon: Zap, sub: `${data.low_score} low-score` },
  ];

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map(({ title, value, icon: Icon, sub }) => (
        <Card key={title}>
          <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
            <Icon className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{value}</div>
            <p className="text-xs text-muted-foreground">{sub}</p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
