"use client";

import { Badge } from "@/components/ui/badge";
import { Brain } from "lucide-react";
import type { EpisodicEvent } from "@/lib/types";
import { motion } from "framer-motion";

interface BrainMemoryEventsProps {
  events: EpisodicEvent[];
}

const listVariants = {
  hidden: {},
  visible: { transition: { staggerChildren: 0.04 } },
};

const itemVariants = {
  hidden: { opacity: 0, x: -10 },
  visible: { opacity: 1, x: 0, transition: { duration: 0.3, ease: "easeOut" as const } },
};

const typeStyles: Record<string, { color: string; label: string }> = {
  preference: { color: "bg-blue-500/20 text-blue-400 border-blue-500/30", label: "Preference" },
  insight: { color: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30", label: "Insight" },
  workflow: { color: "bg-purple-500/20 text-purple-400 border-purple-500/30", label: "Workflow" },
  correction: { color: "bg-amber-500/20 text-amber-400 border-amber-500/30", label: "Correction" },
  question_pattern: { color: "bg-cyan-500/20 text-cyan-400 border-cyan-500/30", label: "Pattern" },
};

function relativeTime(dateStr: string): string {
  const now = Date.now();
  const then = new Date(dateStr).getTime();
  const diffMs = now - then;
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return `${Math.floor(days / 30)}mo ago`;
}

function ConfidenceDot({ confidence }: { confidence: number }) {
  const color =
    confidence >= 0.8
      ? "bg-emerald-400"
      : confidence >= 0.5
        ? "bg-amber-400"
        : "bg-zinc-400";
  return <span className={`inline-block h-1.5 w-1.5 rounded-full ${color}`} />;
}

export function BrainMemoryEvents({ events }: BrainMemoryEventsProps) {
  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
        <Brain className="mx-auto mb-2 h-5 w-5 opacity-50" />
        Chat with your digest to build long-term memory. Events are extracted from conversations.
      </div>
    );
  }

  return (
    <motion.div
      className="space-y-2"
      variants={listVariants}
      initial="hidden"
      animate="visible"
    >
      {events.slice(0, 8).map((event) => {
        const style = typeStyles[event.type] ?? typeStyles.insight;
        return (
          <motion.div
            key={event.id}
            variants={itemVariants}
            className="rounded-lg border p-2.5"
          >
            <div className="flex items-center gap-2 mb-1">
              <Badge
                variant="outline"
                className={`text-[10px] px-1.5 py-0 shrink-0 ${style.color}`}
              >
                {style.label}
              </Badge>
              <span className="text-xs font-medium truncate flex-1">
                {event.topic}
              </span>
              <div className="flex items-center gap-1.5 shrink-0">
                <ConfidenceDot confidence={event.confidence} />
                <span className="text-[10px] text-muted-foreground/70 tabular-nums">
                  {relativeTime(event.created_at)}
                </span>
              </div>
            </div>
            <p className="text-xs text-muted-foreground line-clamp-1">
              {event.outcome}
            </p>
            {event.domain && (
              <Badge variant="secondary" className="text-[10px] px-1.5 py-0 mt-1">
                {event.domain}
              </Badge>
            )}
          </motion.div>
        );
      })}
    </motion.div>
  );
}
