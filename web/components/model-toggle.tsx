"use client";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface ModelToggleProps {
  model: "haiku" | "sonnet";
  onChange: (model: "haiku" | "sonnet") => void;
}

export function ModelToggle({ model, onChange }: ModelToggleProps) {
  return (
    <div className="flex items-center gap-1 rounded-md border p-0.5">
      <Button
        variant="ghost"
        size="sm"
        className={cn(
          "h-6 px-2 text-xs",
          model === "haiku" && "bg-accent text-accent-foreground",
        )}
        onClick={() => onChange("haiku")}
      >
        Haiku
      </Button>
      <Button
        variant="ghost"
        size="sm"
        className={cn(
          "h-6 px-2 text-xs",
          model === "sonnet" && "bg-accent text-accent-foreground",
        )}
        onClick={() => onChange("sonnet")}
      >
        Sonnet
      </Button>
    </div>
  );
}
