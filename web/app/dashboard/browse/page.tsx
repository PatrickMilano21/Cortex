"use client";

import { Suspense, useState, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import { Input } from "@/components/ui/input";
import { Search } from "lucide-react";
import { useSearch, useItems } from "@/hooks/use-digest";
import { useDebounce } from "@/hooks/use-debounce";
import { DigestTable } from "@/components/digest-table";
import { FilterBar } from "@/components/filter-bar";
import { ItemDetailPanel } from "@/components/item-detail-panel";
import { Skeleton } from "@/components/ui/skeleton";
import type { DigestItem, ListFilters } from "@/lib/types";

function BrowseContent() {
  const searchParams = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const debouncedQuery = useDebounce(query, 300);
  const [filters, setFilters] = useState<ListFilters>(() => {
    const f: ListFilters = {};
    const domain = searchParams.get("domain");
    const minScore = searchParams.get("min_score");
    const priority = searchParams.get("priority");
    if (domain) f.domain = domain;
    if (minScore) f.min_score = Number(minScore);
    if (priority) f.priority = priority;
    return f;
  });
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const s = searchParams.get("selected");
    return s ? Number(s) : null;
  });

  const isSearching = debouncedQuery.trim().length > 0;
  const searchResult = useSearch(isSearching ? debouncedQuery : null);
  const listResult = useItems(isSearching ? undefined : filters);

  const items = isSearching ? searchResult.data?.items : listResult.data?.items;
  const isLoading = isSearching ? searchResult.isLoading : listResult.isLoading;
  const count = isSearching ? searchResult.data?.count : listResult.data?.count;

  useEffect(() => {
    const q = searchParams.get("q");
    if (q && !query) setQuery(q);
  }, [searchParams, query]);

  const handleRowClick = (item: DigestItem) => setSelectedId(item.id);
  const handlePanelClose = () => setSelectedId(null);
  const handleDeleted = () => {
    setSelectedId(null);
    searchResult.mutate();
    listResult.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Browse</h1>
        <p className="text-muted-foreground">
          Search and filter your digest items.
          {count !== undefined && ` ${count} result${count !== 1 ? "s" : ""}`}
        </p>
      </div>

      <div className="relative max-w-md">
        <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          placeholder="Full-text search..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="pl-9"
        />
      </div>

      {!isSearching && <FilterBar filters={filters} onChange={setFilters} />}

      {isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : items ? (
        <DigestTable data={items} onRowClick={handleRowClick} />
      ) : null}

      <ItemDetailPanel
        itemId={selectedId}
        open={selectedId !== null}
        onClose={handlePanelClose}
        onDeleted={handleDeleted}
      />
    </div>
  );
}

export default function BrowsePage() {
  return (
    <Suspense fallback={
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Browse</h1>
          <p className="text-muted-foreground">Loading...</p>
        </div>
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      </div>
    }>
      <BrowseContent />
    </Suspense>
  );
}
