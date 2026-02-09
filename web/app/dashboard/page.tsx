"use client";

import { StatsCards } from "@/components/stats-cards";
import { RecentItems } from "@/components/recent-items";
import { SearchInput } from "@/components/search-input";
import { EmergingTopics } from "@/components/emerging-topics";

export default function DashboardPage() {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Dashboard</h1>
        <p className="text-muted-foreground">Your intelligence briefing at a glance.</p>
      </div>

      <StatsCards />

      <div className="max-w-md">
        <SearchInput />
      </div>

      <div>
        <h2 className="mb-4 text-lg font-semibold">Emerging Topics</h2>
        <EmergingTopics />
      </div>

      <div>
        <h2 className="mb-4 text-lg font-semibold">Recent Items</h2>
        <RecentItems />
      </div>
    </div>
  );
}
