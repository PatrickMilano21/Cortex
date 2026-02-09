import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const styles: Record<string, string> = {
  "must-read": "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  read: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  skim: "bg-zinc-500/20 text-zinc-400 border-zinc-500/30",
};

export function PriorityBadge({ priority }: { priority: string }) {
  if (!priority) return null;
  return (
    <Badge variant="outline" className={cn(styles[priority] || styles.skim)}>
      {priority}
    </Badge>
  );
}
