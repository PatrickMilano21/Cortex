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
  AgentSuggestionListResponse,
  AgentSuggestRequest,
  AgentSuggestResponse,
  AgentApproveResponse,
  AgentExecuteResponse,
  AgentRejectResponse,
  AgentProfileResponse,
  AgentInsightsResponse,
  EpisodicEventListResponse,
  DomainMetricsResponse,
  ConversationListResponse,
  Conversation,
  MessageListResponse,
  ChatStatsResponse,
  ExplorerResponse,
  ExplorerRefineResponse,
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

export function useDismissSuggestion() {
  return useSWRMutation("/api/suggestions/dismiss", dismissSuggestionFetcher);
}

// --- Brain / Intelligence hooks ---

export function useAgentProfile() {
  return useSWR<AgentProfileResponse>("/api/agent/profile", fetcher, {
    dedupingInterval: 60000,
  });
}

export function useAgentInsights() {
  return useSWR<AgentInsightsResponse>("/api/agent/insights", fetcher, {
    dedupingInterval: 60000,
  });
}

export function useEpisodicEvents(type?: string, domain?: string) {
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  if (domain) params.set("domain", domain);
  const qs = params.toString();
  return useSWR<EpisodicEventListResponse>(
    `/api/chat/events${qs ? `?${qs}` : ""}`,
    fetcher,
  );
}

export function useDomainMetrics() {
  return useSWR<DomainMetricsResponse>("/api/brain/domain-metrics", fetcher);
}

// --- Agent 2 hooks ---

export function useAgentSuggestions(status?: string, domain?: string) {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (domain) params.set("domain", domain);
  const qs = params.toString();
  return useSWR<AgentSuggestionListResponse>(
    `/api/agent/suggestions${qs ? `?${qs}` : ""}`,
    fetcher,
  );
}

async function sendToAgentFetcher(
  _key: string,
  { arg }: { arg: AgentSuggestRequest }
): Promise<AgentSuggestResponse> {
  return postJSON<AgentSuggestResponse>("/api/agent/suggest", arg);
}

export function useSendToAgent() {
  return useSWRMutation("/api/agent/suggest", sendToAgentFetcher);
}

async function approveAgentSuggestionFetcher(
  _key: string,
  { arg }: { arg: { id: number; reason?: string } }
): Promise<AgentApproveResponse> {
  return postJSON<AgentApproveResponse>(
    `/api/agent/suggestions/${arg.id}/approve`,
    { reason: arg.reason },
  );
}

export function useApproveAgentSuggestion() {
  return useSWRMutation("/api/agent/suggestions/approve", approveAgentSuggestionFetcher);
}

async function executeAgentSuggestionFetcher(
  _key: string,
  { arg }: { arg: { id: number } }
): Promise<AgentExecuteResponse> {
  return postJSON<AgentExecuteResponse>(
    `/api/agent/suggestions/${arg.id}/execute`,
    {},
  );
}

export function useExecuteAgentSuggestion() {
  return useSWRMutation("/api/agent/suggestions/execute", executeAgentSuggestionFetcher);
}

async function rejectAgentSuggestionFetcher(
  _key: string,
  { arg }: { arg: { id: number; reason?: string } }
): Promise<AgentRejectResponse> {
  return postJSON<AgentRejectResponse>(
    `/api/agent/suggestions/${arg.id}/reject`,
    { reason: arg.reason },
  );
}

export function useRejectAgentSuggestion() {
  return useSWRMutation("/api/agent/suggestions/reject", rejectAgentSuggestionFetcher);
}

async function editAgentSuggestionFetcher(
  _key: string,
  { arg }: { arg: { id: number; proposed_content: string } }
): Promise<{ status: string; id: number }> {
  return postJSON(`/api/agent/suggestions/${arg.id}/edit`, {
    proposed_content: arg.proposed_content,
  });
}

export function useEditAgentSuggestion() {
  return useSWRMutation("/api/agent/suggestions/edit", editAgentSuggestionFetcher);
}

// --- Chat hooks ---

export function useConversations(limit = 50) {
  return useSWR<ConversationListResponse>(
    `/api/chat/conversations?limit=${limit}`,
    fetcher,
  );
}

export function useConversation(id: number | null) {
  return useSWR<Conversation>(
    id ? `/api/chat/conversations/${id}` : null,
    fetcher,
  );
}

export function useConversationMessages(id: number | null, limit = 20) {
  return useSWR<MessageListResponse>(
    id ? `/api/chat/conversations/${id}/messages?limit=${limit}` : null,
    fetcher,
    { revalidateOnFocus: false },
  );
}

export function useChatStats() {
  return useSWR<ChatStatsResponse>("/api/chat/stats", fetcher);
}

async function deleteConversationFetcher(
  _key: string,
  { arg }: { arg: { id: number } },
): Promise<{ deleted: boolean; id: number }> {
  return deleteRequest(`/api/chat/conversations/${arg.id}`);
}

export function useDeleteConversation() {
  return useSWRMutation("/api/chat/conversations/delete", deleteConversationFetcher);
}

async function endConversationFetcher(
  _key: string,
  { arg }: { arg: { id: number } },
): Promise<{ status: string; summary: Record<string, unknown> | null }> {
  return postJSON(`/api/chat/conversations/${arg.id}/end`, {});
}

export function useEndConversation() {
  return useSWRMutation("/api/chat/conversations/end", endConversationFetcher);
}

// --- Explorer hooks ---

async function refineQuestionFetcher(
  _key: string,
  { arg }: { arg: { question: string } },
): Promise<ExplorerRefineResponse> {
  return postJSON<ExplorerRefineResponse>("/api/explorer/refine", arg);
}

export function useRefineQuestion() {
  return useSWRMutation("/api/explorer/refine", refineQuestionFetcher);
}

async function generateDiagramFetcher(
  _key: string,
  { arg }: { arg: { question: string } },
): Promise<ExplorerResponse> {
  return postJSON<ExplorerResponse>("/api/explorer/generate", arg);
}

export function useGenerateDiagram() {
  return useSWRMutation("/api/explorer/generate", generateDiagramFetcher);
}
