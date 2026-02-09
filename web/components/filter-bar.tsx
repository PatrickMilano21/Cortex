"use client";

import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { X } from "lucide-react";
import type { ListFilters } from "@/lib/types";

interface FilterBarProps {
  filters: ListFilters;
  onChange: (filters: ListFilters) => void;
}

export function FilterBar({ filters, onChange }: FilterBarProps) {
  const set = (key: keyof ListFilters, value: string | number | undefined) => {
    onChange({ ...filters, [key]: value });
  };

  const hasFilters = filters.min_score !== undefined || filters.domain || filters.priority || filters.since || filters.until;

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Select
        value={filters.min_score !== undefined ? String(filters.min_score) : "all"}
        onValueChange={(v) => set("min_score", v === "all" ? undefined : Number(v))}
      >
        <SelectTrigger className="w-32">
          <SelectValue placeholder="Min Score" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Any Score</SelectItem>
          <SelectItem value="8">8+ (Must-Read)</SelectItem>
          <SelectItem value="5">5+ (Notable)</SelectItem>
          <SelectItem value="1">1+ (Scored)</SelectItem>
        </SelectContent>
      </Select>

      <Select
        value={filters.priority || "all"}
        onValueChange={(v) => set("priority", v === "all" ? undefined : v)}
      >
        <SelectTrigger className="w-32">
          <SelectValue placeholder="Priority" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Any Priority</SelectItem>
          <SelectItem value="must-read">Must-Read</SelectItem>
          <SelectItem value="read">Read</SelectItem>
          <SelectItem value="skim">Skim</SelectItem>
        </SelectContent>
      </Select>

      <Select
        value={filters.domain || "all"}
        onValueChange={(v) => set("domain", v === "all" ? undefined : v)}
      >
        <SelectTrigger className="w-32">
          <SelectValue placeholder="Domain" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Any Domain</SelectItem>
          <SelectItem value="engineering">Engineering</SelectItem>
          <SelectItem value="trading">Trading</SelectItem>
          <SelectItem value="career">Career</SelectItem>
          <SelectItem value="learning">Learning</SelectItem>
        </SelectContent>
      </Select>

      <Input
        type="date"
        placeholder="Since"
        value={filters.since || ""}
        onChange={(e) => set("since", e.target.value || undefined)}
        className="w-36"
      />

      <Input
        type="date"
        placeholder="Until"
        value={filters.until || ""}
        onChange={(e) => set("until", e.target.value || undefined)}
        className="w-36"
      />

      {hasFilters && (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onChange({})}
          className="gap-1 text-muted-foreground"
        >
          <X className="h-3 w-3" />
          Clear
        </Button>
      )}
    </div>
  );
}
