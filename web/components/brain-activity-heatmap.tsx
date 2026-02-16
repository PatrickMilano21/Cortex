"use client";

import HeatMap from "@uiw/react-heat-map";
import type { DigestItem } from "@/lib/types";
import { useMemo } from "react";

interface BrainActivityHeatmapProps {
  items: DigestItem[];
}

export function BrainActivityHeatmap({ items }: BrainActivityHeatmapProps) {
  const { heatmapData, startDate, endDate } = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const item of items) {
      if (!item.created_at) continue;
      const d = new Date(item.created_at);
      const key = `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")}`;
      counts[key] = (counts[key] || 0) + 1;
    }
    const data = Object.entries(counts).map(([date, count]) => ({ date, count }));

    const end = new Date();
    const start = new Date();
    start.setMonth(start.getMonth() - 6);

    return { heatmapData: data, startDate: start, endDate: end };
  }, [items]);

  return (
    <div className="overflow-x-auto">
      <HeatMap
        value={heatmapData}
        startDate={startDate}
        endDate={endDate}
        width="100%"
        rectSize={12}
        space={3}
        style={{ color: "oklch(0.556 0 0)" }}
        rectProps={{
          rx: 2,
        }}
        panelColors={{
          0: "oklch(0.205 0 0)",
          1: "oklch(0.30 0.08 158)",
          3: "oklch(0.38 0.12 158)",
          5: "oklch(0.45 0.14 158)",
          8: "oklch(0.55 0.17 158)",
        }}
      />
    </div>
  );
}
