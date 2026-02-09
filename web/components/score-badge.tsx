import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export function ScoreBadge({ score }: { score: number }) {
  const color =
    score >= 8
      ? "bg-emerald-500/20 text-emerald-400 border-emerald-500/30"
      : score >= 5
        ? "bg-amber-500/20 text-amber-400 border-amber-500/30"
        : score >= 1
          ? "bg-red-500/20 text-red-400 border-red-500/30"
          : "bg-zinc-500/20 text-zinc-400 border-zinc-500/30";

  return (
    <Badge variant="outline" className={cn("tabular-nums font-mono", color)}>
      {score}/10
    </Badge>
  );
}
