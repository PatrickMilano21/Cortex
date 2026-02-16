"use client";

import Link from "next/link";
import NumberFlow from "@number-flow/react";

interface BrainStatCardProps {
  icon: React.ReactNode;
  label: string;
  value: number;
  prefix?: string;
  decimals?: number;
  href?: string;
}

export function BrainStatCard({ icon, label, value, prefix, decimals = 0, href }: BrainStatCardProps) {
  const content = (
    <>
      {icon}
      <span className="text-muted-foreground">{label}</span>
      <NumberFlow
        value={value}
        transformTiming={{ duration: 750, easing: "ease-out" }}
        format={
          prefix === "$"
            ? { style: "currency", currency: "USD", minimumFractionDigits: decimals, maximumFractionDigits: decimals }
            : { minimumFractionDigits: decimals, maximumFractionDigits: decimals }
        }
        className="font-semibold tabular-nums"
      />
    </>
  );

  if (href) {
    return (
      <Link
        href={href}
        className="flex items-center gap-1.5 rounded-md border bg-muted/30 px-2.5 py-1.5 text-xs hover:bg-muted/50 transition-colors"
      >
        {content}
      </Link>
    );
  }

  return (
    <div className="flex items-center gap-1.5 rounded-md border bg-muted/30 px-2.5 py-1.5 text-xs">
      {content}
    </div>
  );
}
