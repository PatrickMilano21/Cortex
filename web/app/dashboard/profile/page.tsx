"use client";

import {
  useProfile,
  useStats,
  useItems,
  useChatStats,
  useAgentProfile,
  useAgentInsights,
  useEpisodicEvents,
  useDomainMetrics,
} from "@/hooks/use-digest";
import { EmergingTopics } from "@/components/emerging-topics";
import { BrainDiscoveryFeed } from "@/components/brain-discovery-feed";
import { BrainActiveProjects } from "@/components/brain-active-projects";
import { BrainDomainCard } from "@/components/brain-domain-summary";
import { BrainStatCard } from "@/components/brain-stat-card";
import { BrainRadar } from "@/components/brain-radar";
import { BrainActivityHeatmap } from "@/components/brain-activity-heatmap";
import { BrainLearnedPreferences } from "@/components/brain-learned-preferences";
import { BrainMemoryEvents } from "@/components/brain-memory-events";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import Link from "next/link";
import {
  Brain,
  Database,
  BookOpen,
  MessageSquare,
  Star,
  Bot,
  Lightbulb,
  Activity,
  ArrowUpRight,
} from "lucide-react";
import { motion } from "framer-motion";
import NumberFlow from "@number-flow/react";
import type { DomainMetric } from "@/lib/types";

const containerVariants = {
  hidden: {},
  visible: {
    transition: { staggerChildren: 0.06, delayChildren: 0.1 },
  },
};

const tileVariants = {
  hidden: { opacity: 0, y: 20, scale: 0.98 },
  visible: {
    opacity: 1,
    y: 0,
    scale: 1,
    transition: { duration: 0.4, ease: [0.25, 0.1, 0.25, 1] as const },
  },
};

const tileCard =
  "rounded-xl border border-white/[0.06] bg-white/[0.03] backdrop-blur-xl hover:border-white/[0.12] hover:bg-white/[0.05] hover:shadow-lg hover:shadow-primary/5 transition-all duration-300 p-4";

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="text-xs font-medium text-muted-foreground uppercase tracking-wider mb-3">
      {children}
    </h3>
  );
}

function SignalBar({
  icon,
  label,
  value,
  max,
}: {
  icon: React.ReactNode;
  label: string;
  value: number;
  max: number;
}) {
  const pct = max > 0 ? Math.min((value / max) * 100, 100) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <div className="flex items-center gap-1.5 text-muted-foreground">
          {icon}
          {label}
        </div>
        <span className="font-semibold tabular-nums">{value}</span>
      </div>
      <div className="h-1.5 rounded-full bg-muted/50 overflow-hidden">
        <motion.div
          className="h-full rounded-full bg-primary/60"
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.8, ease: "easeOut" }}
        />
      </div>
    </div>
  );
}

export default function BrainPage() {
  const { data: profileData, error: profileError, isLoading: profileLoading } = useProfile();
  const { data: stats } = useStats();
  const { data: itemsData } = useItems({ limit: 50 });
  const { data: chatStats } = useChatStats();
  const { data: agentProfile } = useAgentProfile();
  const { data: agentInsights } = useAgentInsights();
  const { data: episodicEvents } = useEpisodicEvents();
  const { data: domainMetrics } = useDomainMetrics();

  if (profileError) {
    return (
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Brain</h1>
        </div>
        <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-sm text-destructive-foreground">
          Could not load profile. Is the API running on localhost:8000?
        </div>
      </div>
    );
  }

  if (profileLoading || !profileData) {
    return (
      <div className="space-y-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Brain</h1>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton className="h-32 col-span-1 sm:col-span-2 lg:col-span-3" />
          <Skeleton className="h-32" />
          <Skeleton className="h-64 col-span-1 sm:col-span-2" />
          <Skeleton className="h-64 col-span-1 sm:col-span-2" />
          <Skeleton className="h-32 col-span-1 sm:col-span-2" />
          <Skeleton className="h-32 col-span-1 sm:col-span-2" />
          <Skeleton className="h-24 col-span-1 sm:col-span-2 lg:col-span-3" />
          <Skeleton className="h-24" />
          <Skeleton className="h-48 col-span-1 sm:col-span-2" />
          <Skeleton className="h-48 col-span-1 sm:col-span-2" />
          <Skeleton className="h-24 col-span-1 sm:col-span-2 lg:col-span-4" />
        </div>
      </div>
    );
  }

  const { profile, chunk_count } = profileData;
  const items = itemsData?.items ?? [];
  const projects = profile.domains.engineering?.active_projects ?? [];
  const domainEntries = Object.entries(profile.domains);

  // Build domain metrics lookup
  const metricsMap: Record<string, DomainMetric> = {};
  for (const m of domainMetrics?.domains ?? []) {
    metricsMap[m.domain] = m;
  }

  // Profile strength signals
  const totalItems = stats?.total ?? 0;
  const totalConversations = chatStats?.conversations ?? 0;
  const totalAgentDecisions = agentProfile?.total_outcomes ?? 0;
  const totalEvents = episodicEvents?.events?.length ?? 0;

  return (
    <motion.div
      className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
      variants={containerVariants}
      initial="hidden"
      animate="visible"
    >
      {/* ===== Row 1: Identity Header (3-col) + Profile Strength (1-col) ===== */}
      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2 lg:col-span-3`}
      >
        <div className="flex items-center gap-3 mb-2">
          <Brain className="h-7 w-7 text-primary" />
          <h1 className="text-2xl font-bold tracking-tight">{profile.name}</h1>
        </div>
        <p className="text-sm text-muted-foreground leading-relaxed max-w-3xl mb-4">
          {profile.summary}
        </p>
        <div className="flex flex-wrap gap-3">
          <BrainStatCard icon={<Database className="h-3.5 w-3.5" />} label="Items" value={totalItems} href="/dashboard/browse" />
          <BrainStatCard icon={<Star className="h-3.5 w-3.5" />} label="Must-reads" value={stats?.must_reads ?? 0} href="/dashboard/browse?min_score=8" />
          <BrainStatCard icon={<MessageSquare className="h-3.5 w-3.5" />} label="Conversations" value={totalConversations} href="/dashboard/chat" />
          <BrainStatCard icon={<BookOpen className="h-3.5 w-3.5" />} label="Chunks" value={chunk_count} />
        </div>
      </motion.div>

      <motion.div variants={tileVariants} className={`${tileCard}`}>
        <SectionLabel>Profile Strength</SectionLabel>
        <div className="space-y-3">
          <SignalBar icon={<Database className="h-3 w-3" />} label="Items" value={totalItems} max={100} />
          <SignalBar icon={<MessageSquare className="h-3 w-3" />} label="Conversations" value={totalConversations} max={20} />
          <SignalBar icon={<Bot className="h-3 w-3" />} label="Agent Decisions" value={totalAgentDecisions} max={30} />
          <SignalBar icon={<Lightbulb className="h-3 w-3" />} label="Events" value={totalEvents} max={20} />
        </div>
      </motion.div>

      {/* ===== Row 2: Discovery Feed (2-col, row-span-2) + Radar Chart (2-col, row-span-2) ===== */}
      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2 lg:row-span-2`}
      >
        <SectionLabel>Discoveries</SectionLabel>
        <BrainDiscoveryFeed items={items} />
      </motion.div>

      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2 lg:row-span-2`}
      >
        <SectionLabel>Domain Radar</SectionLabel>
        <BrainRadar domains={profile.domains} />
      </motion.div>

      {/* ===== Row 3: Emerging Topics (2-col) + Active Projects (2-col) ===== */}
      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2`}
      >
        <SectionLabel>Emerging Topics</SectionLabel>
        <EmergingTopics />
      </motion.div>

      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2`}
      >
        <SectionLabel>Active Projects</SectionLabel>
        <BrainActiveProjects projects={projects} items={items} />
      </motion.div>

      {/* ===== Row 4: Activity Heatmap (3-col) + Interest Tags (1-col) ===== */}
      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2 lg:col-span-3`}
      >
        <SectionLabel>Activity</SectionLabel>
        <BrainActivityHeatmap items={items} />
      </motion.div>

      <motion.div
        variants={tileVariants}
        className={`${tileCard}`}
      >
        <SectionLabel>Interest Tags</SectionLabel>
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {profile.interest_tags.high.slice(0, 10).map((tag) => (
              <Link key={tag} href={`/dashboard/browse?q=${encodeURIComponent(tag)}`}>
                <Badge className="text-[10px] cursor-pointer hover:bg-primary/80 transition-colors">{tag}</Badge>
              </Link>
            ))}
          </div>
          {profile.interest_tags.low.length > 0 && (
            <>
              <div className="border-t border-border/50" />
              <div className="flex flex-wrap gap-1.5">
                {profile.interest_tags.low.slice(0, 5).map((tag) => (
                  <Link key={tag} href={`/dashboard/browse?q=${encodeURIComponent(tag)}`}>
                    <Badge variant="secondary" className="text-[10px] cursor-pointer hover:bg-secondary/80 transition-colors">{tag}</Badge>
                  </Link>
                ))}
              </div>
            </>
          )}
        </div>
      </motion.div>

      {/* ===== Row 5: Learned Preferences (2-col) + Memory Events (2-col) ===== */}
      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2`}
      >
        <Link href="/dashboard/agent" className="group flex items-center gap-1.5 mb-3">
          <h3 className="text-xs font-medium text-muted-foreground uppercase tracking-wider group-hover:text-foreground transition-colors">
            Learned Preferences
          </h3>
          <ArrowUpRight className="h-3 w-3 text-muted-foreground/50 group-hover:text-foreground transition-colors" />
        </Link>
        <BrainLearnedPreferences
          agentProfile={agentProfile}
          agentInsights={agentInsights}
        />
      </motion.div>

      <motion.div
        variants={tileVariants}
        className={`${tileCard} col-span-1 sm:col-span-2`}
      >
        <Link href="/dashboard/chat" className="group flex items-center gap-1.5 mb-3">
          <h3 className="text-xs font-medium text-muted-foreground uppercase tracking-wider group-hover:text-foreground transition-colors">
            Episodic Memory
          </h3>
          <ArrowUpRight className="h-3 w-3 text-muted-foreground/50 group-hover:text-foreground transition-colors" />
        </Link>
        <BrainMemoryEvents events={episodicEvents?.events ?? []} />
      </motion.div>

      {/* ===== Row 6: Domain Cards (4-col sub-grid) ===== */}
      <motion.div
        variants={tileVariants}
        className="col-span-1 sm:col-span-2 lg:col-span-4"
      >
        <motion.div
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
          initial="hidden"
          animate="visible"
          variants={{ hidden: {}, visible: { transition: { staggerChildren: 0.06 } } }}
        >
          {domainEntries.map(([name, domain]) => (
            <BrainDomainCard
              key={name}
              name={name}
              domain={domain}
              metrics={metricsMap[name]}
            />
          ))}
        </motion.div>
      </motion.div>
    </motion.div>
  );
}
