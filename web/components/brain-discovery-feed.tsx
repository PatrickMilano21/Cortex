"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { ScoreBadge } from "@/components/score-badge";
import { Sparkles, Flame } from "lucide-react";
import type { DigestItem } from "@/lib/types";
import { useMemo } from "react";
import { motion } from "framer-motion";

interface BrainDiscoveryFeedProps {
  items: DigestItem[];
}

const listVariants = {
  hidden: {},
  visible: { transition: { staggerChildren: 0.05 } },
};

const itemVariants = {
  hidden: { opacity: 0, x: -10 },
  visible: { opacity: 1, x: 0, transition: { duration: 0.3, ease: "easeOut" as const } },
};

export function BrainDiscoveryFeed({ items }: BrainDiscoveryFeedProps) {
  const discoveries = useMemo(() => {
    const filtered = items.filter(
      (item) => item.novelty_score >= 7 || item.relevance_score >= 8
    );
    return filtered
      .sort((a, b) => {
        const da = a.created_at ? new Date(a.created_at).getTime() : 0;
        const db = b.created_at ? new Date(b.created_at).getTime() : 0;
        return db - da;
      })
      .slice(0, 8);
  }, [items]);

  if (discoveries.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
        <Sparkles className="mx-auto mb-2 h-5 w-5 text-amber-400/50" />
        Process more content to see discoveries here.
      </div>
    );
  }

  const threeDaysAgo = Date.now() - 3 * 24 * 60 * 60 * 1000;

  return (
    <motion.div
      className="space-y-2"
      variants={listVariants}
      initial="hidden"
      animate="visible"
    >
      {discoveries.map((item) => {
        const isNew =
          item.created_at && new Date(item.created_at).getTime() > threeDaysAgo;
        const highNovelty = item.novelty_score >= 8;
        const scoreBorder =
          item.relevance_score >= 8
            ? "border-l-2 border-l-emerald-500/50"
            : item.relevance_score >= 5
              ? "border-l-2 border-l-amber-500/30"
              : "border-l-2 border-l-zinc-500/20";
        return (
          <motion.div key={item.id} variants={itemVariants}>
            <Link
              href={`/dashboard/browse?selected=${item.id}`}
              className={`flex items-center gap-3 rounded-lg border p-3 transition-all hover:bg-muted/50 hover:translate-x-0.5 ${scoreBorder} ${
                highNovelty
                  ? "ring-1 ring-amber-500/20 shadow-sm shadow-amber-500/10"
                  : ""
              }`}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm font-medium">
                    {item.title || "Untitled"}
                  </span>
                  {isNew && (
                    <Badge className="bg-blue-500/20 text-blue-400 border-blue-500/30 text-[10px] px-1.5 py-0 shrink-0">
                      new
                    </Badge>
                  )}
                </div>
                {item.tags.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {item.tags.slice(0, 3).map((tag) => (
                      <span key={tag} className="text-[11px] text-muted-foreground">
                        {tag}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <ScoreBadge score={item.relevance_score} />
                {item.novelty_score >= 7 && (
                  <Badge
                    variant="outline"
                    className="bg-amber-500/20 text-amber-400 border-amber-500/30 tabular-nums font-mono gap-1"
                  >
                    <Flame className="h-3 w-3" />
                    {item.novelty_score}
                  </Badge>
                )}
              </div>
            </Link>
          </motion.div>
        );
      })}
    </motion.div>
  );
}
