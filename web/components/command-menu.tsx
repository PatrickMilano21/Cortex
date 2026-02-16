"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  CommandDialog,
  CommandInput,
  CommandList,
  CommandEmpty,
  CommandGroup,
  CommandItem,
  CommandSeparator,
} from "@/components/ui/command";
import { useSearch } from "@/hooks/use-digest";
import { useDebounce } from "@/hooks/use-debounce";
import { ScoreBadge } from "@/components/score-badge";
import {
  Brain, LayoutDashboard, Search, Upload, MessageSquare, Bot, Network,
  ArrowRight, Plus,
} from "lucide-react";

export function CommandMenu() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounce(query, 250);
  const router = useRouter();

  const { data: searchData } = useSearch(
    debouncedQuery.length >= 2 ? debouncedQuery : null,
    5
  );

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setOpen((prev) => !prev);
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  const go = useCallback(
    (path: string) => {
      setOpen(false);
      setQuery("");
      router.push(path);
    },
    [router]
  );

  return (
    <CommandDialog open={open} onOpenChange={setOpen}>
      <CommandInput
        placeholder="Search items, navigate..."
        value={query}
        onValueChange={setQuery}
      />
      <CommandList>
        <CommandEmpty>No results found.</CommandEmpty>

        <CommandGroup heading="Navigation">
          <CommandItem onSelect={() => go("/dashboard/profile")}>
            <Brain className="mr-2 h-4 w-4" /> Brain
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard")}>
            <LayoutDashboard className="mr-2 h-4 w-4" /> Feed
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/browse")}>
            <Search className="mr-2 h-4 w-4" /> Browse
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/upload")}>
            <Upload className="mr-2 h-4 w-4" /> Upload
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/chat")}>
            <MessageSquare className="mr-2 h-4 w-4" /> Chat
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/agent")}>
            <Bot className="mr-2 h-4 w-4" /> Agent
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/explorer")}>
            <Network className="mr-2 h-4 w-4" /> Explorer
          </CommandItem>
        </CommandGroup>

        <CommandSeparator />

        <CommandGroup heading="Actions">
          <CommandItem onSelect={() => go("/dashboard/upload")}>
            <ArrowRight className="mr-2 h-4 w-4" /> Process a URL
          </CommandItem>
          <CommandItem onSelect={() => go("/dashboard/chat")}>
            <Plus className="mr-2 h-4 w-4" /> New Chat
          </CommandItem>
        </CommandGroup>

        {searchData && searchData.items.length > 0 && (
          <>
            <CommandSeparator />
            <CommandGroup heading="Search Results">
              {searchData.items.map((item) => (
                <CommandItem
                  key={item.id}
                  onSelect={() => go(`/dashboard/browse?selected=${item.id}`)}
                >
                  <div className="flex flex-1 items-center justify-between gap-2 min-w-0">
                    <span className="truncate text-sm">{item.title || "Untitled"}</span>
                    <ScoreBadge score={item.relevance_score} />
                  </div>
                </CommandItem>
              ))}
            </CommandGroup>
          </>
        )}
      </CommandList>
    </CommandDialog>
  );
}
