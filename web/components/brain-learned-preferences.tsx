"use client";

import { Badge } from "@/components/ui/badge";
import { Bot, TrendingUp, TrendingDown } from "lucide-react";
import type { AgentProfileResponse, AgentInsightsResponse } from "@/lib/types";
import { motion } from "framer-motion";

interface BrainLearnedPreferencesProps {
  agentProfile?: AgentProfileResponse;
  agentInsights?: AgentInsightsResponse;
}

const listVariants = {
  hidden: {},
  visible: { transition: { staggerChildren: 0.04 } },
};

const itemVariants = {
  hidden: { opacity: 0, x: -10 },
  visible: { opacity: 1, x: 0, transition: { duration: 0.3, ease: "easeOut" as const } },
};

const confidenceColor: Record<string, string> = {
  high: "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  medium: "bg-amber-500/20 text-amber-400 border-amber-500/30",
  low: "bg-zinc-500/20 text-zinc-400 border-zinc-500/30",
};

function StatsBar({ agentProfile }: { agentProfile: AgentProfileResponse }) {
  const stats = agentProfile.acceptance_stats as Record<string, { accepted?: number; rejected?: number }>;
  const domainStats = agentProfile.domain_stats as Record<string, { accepted?: number; rejected?: number }>;

  // Compute overall acceptance rate
  let totalAccepted = 0;
  let totalRejected = 0;
  for (const val of Object.values(stats)) {
    totalAccepted += val.accepted ?? 0;
    totalRejected += val.rejected ?? 0;
  }
  const total = totalAccepted + totalRejected;
  const acceptanceRate = total > 0 ? Math.round((totalAccepted / total) * 100) : 0;

  // Find top domain
  let topDomain = "";
  let topCount = 0;
  for (const [domain, val] of Object.entries(domainStats)) {
    const count = (val.accepted ?? 0) + (val.rejected ?? 0);
    if (count > topCount) {
      topCount = count;
      topDomain = domain;
    }
  }

  // Find top suggestion type
  let topType = "";
  let topTypeCount = 0;
  for (const [type, val] of Object.entries(stats)) {
    const count = (val.accepted ?? 0) + (val.rejected ?? 0);
    if (count > topTypeCount) {
      topTypeCount = count;
      topType = type;
    }
  }

  return (
    <div className="grid grid-cols-2 gap-2 mb-3">
      <div className="rounded-md border bg-muted/30 px-2.5 py-1.5">
        <div className="text-[10px] text-muted-foreground">Decisions</div>
        <div className="text-sm font-semibold tabular-nums">{agentProfile.total_outcomes}</div>
      </div>
      <div className="rounded-md border bg-muted/30 px-2.5 py-1.5">
        <div className="text-[10px] text-muted-foreground">Acceptance</div>
        <div className="flex items-center gap-1">
          <span className="text-sm font-semibold tabular-nums">{acceptanceRate}%</span>
          {acceptanceRate >= 60 ? (
            <TrendingUp className="h-3 w-3 text-emerald-400" />
          ) : acceptanceRate > 0 ? (
            <TrendingDown className="h-3 w-3 text-amber-400" />
          ) : null}
        </div>
      </div>
      {topDomain && (
        <div className="rounded-md border bg-muted/30 px-2.5 py-1.5">
          <div className="text-[10px] text-muted-foreground">Top Domain</div>
          <div className="text-sm font-semibold capitalize truncate">{topDomain}</div>
        </div>
      )}
      {topType && (
        <div className="rounded-md border bg-muted/30 px-2.5 py-1.5">
          <div className="text-[10px] text-muted-foreground">Top Type</div>
          <div className="text-sm font-semibold truncate">{topType.replace(/_/g, " ")}</div>
        </div>
      )}
    </div>
  );
}

export function BrainLearnedPreferences({
  agentProfile,
  agentInsights,
}: BrainLearnedPreferencesProps) {
  const hasProfile = agentProfile && agentProfile.total_outcomes > 0;
  const insights = agentInsights?.insights ?? [];

  if (!hasProfile && insights.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
        <Bot className="mx-auto mb-2 h-5 w-5 opacity-50" />
        Process items through Agent 2 and approve/reject suggestions to build behavioral patterns.
      </div>
    );
  }

  return (
    <div>
      {hasProfile && <StatsBar agentProfile={agentProfile} />}

      {insights.length > 0 && (
        <motion.div
          className="space-y-2"
          variants={listVariants}
          initial="hidden"
          animate="visible"
        >
          {insights.slice(0, 6).map((insight, i) => (
            <motion.div
              key={`${insight.category}-${i}`}
              variants={itemVariants}
              className="rounded-lg border p-2.5 space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium truncate capitalize">
                  {insight.category.replace(/_/g, " ")}
                </span>
                <Badge
                  variant="outline"
                  className={`text-[10px] px-1.5 py-0 shrink-0 ${
                    confidenceColor[insight.confidence] ?? confidenceColor.medium
                  }`}
                >
                  {insight.confidence}
                </Badge>
              </div>
              <p className="text-xs text-muted-foreground line-clamp-2">
                {insight.text}
              </p>
              {insight.supporting_evidence && (
                <p className="text-[10px] text-muted-foreground/70 italic line-clamp-1">
                  {insight.supporting_evidence}
                </p>
              )}
            </motion.div>
          ))}
        </motion.div>
      )}
    </div>
  );
}
