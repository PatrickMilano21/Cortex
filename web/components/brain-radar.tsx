"use client";

import { ResponsiveRadar } from "@nivo/radar";
import type { ProfileDomain } from "@/lib/types";

interface BrainRadarProps {
  domains: Record<string, ProfileDomain>;
}

export function BrainRadar({ domains }: BrainRadarProps) {
  const eng = domains.engineering ?? {};
  const trd = domains.trading ?? {};
  const car = domains.career ?? {};
  const lrn = domains.learning ?? {};

  const data = [
    { dimension: "Skills", value: Math.min((eng.skills?.length ?? 0), 10) },
    { dimension: "Projects", value: Math.min((eng.active_projects?.length ?? 0), 10) },
    { dimension: "Learning", value: Math.min((lrn.topics?.length ?? 0), 10) },
    { dimension: "Strategies", value: Math.min(((trd.strategies?.length ?? 0) + (trd.key_themes?.length ?? 0)), 10) },
    { dimension: "Experience", value: Math.min(((car.previous_roles?.length ?? 0) + 1), 10) },
    { dimension: "Systems", value: Math.min((trd.systems_built?.length ?? 0), 10) },
  ];

  return (
    <div className="h-[280px]">
      <ResponsiveRadar
        data={data}
        keys={["value"]}
        indexBy="dimension"
        maxValue={10}
        margin={{ top: 40, right: 60, bottom: 40, left: 60 }}
        curve="linearClosed"
        borderWidth={2}
        borderColor="oklch(0.55 0.17 158)"
        gridLevels={5}
        gridShape="circular"
        gridLabelOffset={16}
        enableDots={true}
        dotSize={6}
        dotColor="oklch(0.55 0.17 158)"
        dotBorderWidth={0}
        colors={["oklch(0.55 0.17 158)"]}
        fillOpacity={0.15}
        blendMode="normal"
        animate={true}
        motionConfig="gentle"
        theme={{
          text: { fill: "oklch(0.708 0 0)", fontSize: 11 },
          grid: { line: { stroke: "oklch(0.269 0 0)" } },
          tooltip: {
            container: {
              background: "oklch(0.141 0 0)",
              color: "oklch(0.708 0 0)",
              fontSize: 12,
              borderRadius: "6px",
              border: "1px solid oklch(0.269 0 0)",
            },
          },
        }}
      />
    </div>
  );
}
