"use client";

import Link from "next/link";
import { CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import type { ProfileDomain, DomainMetric } from "@/lib/types";
import { motion } from "framer-motion";

interface BrainDomainCardProps {
  name: string;
  domain: ProfileDomain;
  metrics?: DomainMetric;
}

const borderColors: Record<string, string> = {
  engineering: "border-l-blue-500",
  trading: "border-l-emerald-500",
  career: "border-l-amber-500",
  learning: "border-l-purple-500",
};

function domainStat(name: string, domain: ProfileDomain): string {
  switch (name) {
    case "engineering":
      return `${domain.skills?.length ?? 0} skills`;
    case "trading":
      return domain.experience ?? "Trading";
    case "career":
      return domain.current_role
        ? `${domain.current_role.title} @ ${domain.current_role.company}`
        : "Career";
    case "learning":
      return `${domain.topics?.length ?? 0} active topics`;
    default:
      return "";
  }
}

const cardVariants = {
  hidden: { opacity: 0, y: 10 },
  visible: { opacity: 1, y: 0, transition: { duration: 0.3, ease: "easeOut" as const } },
};

function relativeTime(dateStr: string): string {
  const now = Date.now();
  const then = new Date(dateStr).getTime();
  const diffMs = now - then;
  const hrs = Math.floor(diffMs / 3600000);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return `${Math.floor(days / 30)}mo ago`;
}

function scoreColor(score: number): string {
  if (score >= 8) return "text-emerald-400";
  if (score >= 5) return "text-amber-400";
  return "text-zinc-400";
}

export function BrainDomainCard({ name, domain, metrics }: BrainDomainCardProps) {
  const borderColor = borderColors[name] ?? "border-l-zinc-500";

  return (
    <motion.div variants={cardVariants}>
      <Link
        href={`/dashboard/browse?domain=${encodeURIComponent(name)}`}
        className={`block rounded-lg border border-l-2 ${borderColor} border-border/50 bg-card/80 backdrop-blur-sm hover:border-border hover:shadow-md transition-all duration-200`}
      >
        <CardContent className="p-3 space-y-1.5">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-semibold capitalize">{name}</h4>
            {metrics && metrics.item_count > 0 && (
              <Badge variant="secondary" className="text-[10px] px-1.5 py-0 tabular-nums">
                {metrics.item_count} item{metrics.item_count !== 1 ? "s" : ""}
              </Badge>
            )}
          </div>
          <p className="text-xs text-muted-foreground line-clamp-2">
            {domain.description ?? ""}
          </p>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-primary">
              {domainStat(name, domain)}
            </span>
            {metrics && metrics.item_count > 0 && (
              <div className="flex items-center gap-2 text-[10px] text-muted-foreground/70 tabular-nums">
                <span className={scoreColor(metrics.avg_score)}>
                  avg {metrics.avg_score}
                </span>
                {metrics.last_item_at && (
                  <span>{relativeTime(metrics.last_item_at)}</span>
                )}
              </div>
            )}
          </div>
        </CardContent>
      </Link>
    </motion.div>
  );
}
