import useSWR from "swr";
import useSWRMutation from "swr/mutation";
import { fetcher, postJSON, deleteRequest } from "@/lib/api";
import type {
  StatsResponse,
  SearchResponse,
  ListResponse,
  DigestItemDetail,
  ProcessResponse,
  ProcessRequest,
  DeleteResponse,
  ProfileResponse,
  ListFilters,
  SuggestionsResponse,
} from "@/lib/types";

// --- Read hooks ---

export function useStats() {
  return useSWR<StatsResponse>("/api/stats", fetcher);
}

export function useSearch(query: string | null, limit = 20) {
  const key = query ? `/api/search?q=${encodeURIComponent(query)}&limit=${limit}` : null;
  return useSWR<SearchResponse>(key, fetcher);
}

export function useItems(filters?: ListFilters) {
  const params = new URLSearchParams();
  if (filters?.min_score !== undefined) params.set("min_score", String(filters.min_score));
  if (filters?.domain) params.set("domain", filters.domain);
  if (filters?.priority) params.set("priority", filters.priority);
  if (filters?.since) params.set("since", filters.since);
  if (filters?.until) params.set("until", filters.until);
  if (filters?.limit) params.set("limit", String(filters.limit));
  const qs = params.toString();
  return useSWR<ListResponse>(`/api/items${qs ? `?${qs}` : ""}`, fetcher);
}

export function useItem(id: number | null) {
  return useSWR<DigestItemDetail>(id ? `/api/items/${id}` : null, fetcher);
}

export function useProfile() {
  return useSWR<ProfileResponse>("/api/profile", fetcher);
}

// --- Mutation hooks ---

async function processItemFetcher(
  _key: string,
  { arg }: { arg: ProcessRequest }
): Promise<ProcessResponse> {
  return postJSON<ProcessResponse>("/api/process", arg);
}

export function useProcessItem() {
  return useSWRMutation("/api/process", processItemFetcher);
}

async function deleteItemFetcher(
  _key: string,
  { arg }: { arg: { id: number } }
): Promise<DeleteResponse> {
  return deleteRequest<DeleteResponse>(`/api/items/${arg.id}`);
}

export function useDeleteItem() {
  return useSWRMutation("/api/items/delete", deleteItemFetcher);
}

// --- Suggestions ---

export function useSuggestions(status?: string) {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const qs = params.toString();
  return useSWR<SuggestionsResponse>(`/api/suggestions${qs ? `?${qs}` : ""}`, fetcher);
}

async function acceptSuggestionFetcher(
  _key: string,
  { arg }: { arg: { topic: string } }
): Promise<{ status: string; topic: string }> {
  return postJSON(`/api/suggestions/${encodeURIComponent(arg.topic)}/accept`, {});
}

export function useAcceptSuggestion() {
  return useSWRMutation("/api/suggestions/accept", acceptSuggestionFetcher);
}

async function dismissSuggestionFetcher(
  _key: string,
  { arg }: { arg: { topic: string } }
): Promise<{ status: string; topic: string }> {
  return postJSON(`/api/suggestions/${encodeURIComponent(arg.topic)}/dismiss`, {});
}
