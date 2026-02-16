"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import type { DigestItem } from "@/lib/types";
import { useMemo } from "react";
import { motion } from "framer-motion";

interface Project {
  name: string;
  status: string;
  description: string;
  tech_stack: string[];
  current_phase?: string;
}

interface BrainActiveProjectsProps {
  projects: Project[];
  items: DigestItem[];
}

const listVariants = {
  hidden: {},
  visible: { transition: { staggerChildren: 0.06 } },
};

const cardVariants = {
  hidden: { opacity: 0, y: 12 },
  visible: { opacity: 1, y: 0, transition: { duration: 0.35, ease: "easeOut" as const } },
};

export function BrainActiveProjects({ projects, items }: BrainActiveProjectsProps) {
  const connectionCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const item of items) {
      for (const conn of item.project_connections) {
        const name = conn.project;
        counts[name] = (counts[name] || 0) + 1;
      }
    }
    return counts;
  }, [items]);

  if (projects.length === 0) return null;

  return (
    <motion.div
      className="grid gap-3 sm:grid-cols-2"
      variants={listVariants}
      initial="hidden"
      animate="visible"
    >
      {projects.map((p) => {
        const count = connectionCounts[p.name] || 0;
        const statusColor =
          p.status === "active"
            ? "bg-emerald-500/20 text-emerald-400 border-emerald-500/30"
            : "bg-zinc-500/20 text-zinc-400 border-zinc-500/30";
        return (
          <motion.div key={p.name} variants={cardVariants}>
            <Card>
              <CardContent className="p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-sm font-semibold truncate">{p.name}</h4>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Badge variant="outline" className={`text-[10px] ${statusColor}`}>
                      {p.status}
                    </Badge>
                    {count > 0 && (
                      <Badge variant="secondary" className="text-[10px]">
                        {count} item{count !== 1 ? "s" : ""}
                      </Badge>
                    )}
                  </div>
                </div>
                <p className="text-xs text-muted-foreground line-clamp-1">
                  {p.description}
                </p>
                <div className="flex flex-wrap gap-1">
                  {p.tech_stack.slice(0, 4).map((t) => (
                    <Badge key={t} variant="outline" className="text-[10px] px-1.5 py-0">
                      {t}
                    </Badge>
                  ))}
                  {p.tech_stack.length > 4 && (
                    <span className="text-[10px] text-muted-foreground">
                      +{p.tech_stack.length - 4}
                    </span>
                  )}
                </div>
              </CardContent>
            </Card>
          </motion.div>
        );
      })}
    </motion.div>
  );
}
