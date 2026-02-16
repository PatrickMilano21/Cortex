// TypeScript types matching the FastAPI Pydantic models in api/app.py

export interface DigestItem {
  id: number;
  url: string | null;
  content_type: string;
  title: string;
  summary: string;
  takeaways: string[];
  tags: string[];
  relevance_score: number;
  relevance_priority: string;
  relevance_reason: string;
  relevance_domains: string[];
  project_connections: ProjectConnection[];
  trend_signal: string;
  dossier_file: string;
  source_file: string;
  markdown_file: string;
  input_tokens: number;
  output_tokens: number;
  cost: number;
  created_at: string | null;
  novelty_score: number;
  new_topics: string[];
  novelty_reason: string;
}

export interface DigestItemDetail extends DigestItem {
  extracted_text: string;
}

export interface ProjectConnection {
  project: string;
  suggestion: string;
}

export interface SearchResponse {
  query: string;
  count: number;
  items: DigestItem[];
}

export interface ListResponse {
  count: number;
  items: DigestItem[];
}

export interface StatsResponse {
  total: number;
  must_reads: number;
  mid_score: number;
  low_score: number;
  unscored: number;
  total_cost: number;
  total_input_tokens: number;
  total_output_tokens: number;
}

export interface ProcessRequest {
  url?: string;
  text?: string;
}

export interface ProcessResponse {
  id: number;
  title: string;
  relevance_score: number;
  relevance_priority: string;
  markdown_file: string;
  cost: number;
  novelty_score: number;
  new_topics: string[];
}

export interface DeleteResponse {
  deleted: boolean;
  id: number;
}

export interface ProfileResponse {
  profile: UserProfile;
  chunk_count: number;
}

export interface UserProfile {
  name: string;
  summary: string;
  domains: Record<string, ProfileDomain>;
  interest_tags: {
    high: string[];
    low: string[];
  };
  content_preferences?: {
    preferred_formats: string[];
    preferred_length: string;
    flag_if: string[];
    skip_if: string[];
  };
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ProfileDomain = Record<string, any>;

export interface ListFilters {
  min_score?: number;
  domain?: string;
  priority?: string;
  since?: string;
  until?: string;
  limit?: number;
}

export interface TopicSuggestion {
  id: number;
  topic: string;
  item_count: number;
  item_ids: number[];
  status: string;
  first_seen: string | null;
  last_seen: string | null;
}

export interface SuggestionsResponse {
  count: number;
  suggestions: TopicSuggestion[];
}

// ---------------------------------------------------------------------------
// Agent 2 Types
// ---------------------------------------------------------------------------

export interface AgentSuggestion {
  id: number;
  digest_item_id: number;
  suggestion_type: string;
  domain: string;
  title: string;
  description: string;
  proposed_content: string;
  target_path: string;
  evidence: string;
  confidence: string;
  status: string;
  user_reason: string | null;
  user_instructions: string;
  created_at: string | null;
  decided_at: string | null;
  executed_at: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  source_title: string;
}

export interface AgentSuggestionListResponse {
  count: number;
  suggestions: AgentSuggestion[];
}

// ---------------------------------------------------------------------------
// Chat Types
// ---------------------------------------------------------------------------

export interface ChatMessage {
  id: number;
  conversation_id: number;
  role: "user" | "assistant";
  content: string;
  sources_used: ChatSource[];
  model_used: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  created_at: string;
}

export interface ChatSource {
  index: number;
  type: "digest" | "profile" | "conversation" | "episodic";
  id: number | string;
  title: string;
  snippet: string;
  score: number;
}

export interface Conversation {
  id: number;
  title: string;
  model: string;
  metadata: Record<string, unknown>;
  summary: ConversationSummary | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationSummary {
  topics_discussed: string[];
  key_outcomes: string[];
  follow_up_needed: string[];
  summary_text: string;
}

export interface ConversationListResponse {
  count: number;
  conversations: Conversation[];
}

export interface MessageListResponse {
  count: number;
  messages: ChatMessage[];
}

export interface ChatRequest {
  conversation_id?: number | null;
  message: string;
  model?: string;
}

export interface ChatSSEEvent {
  type: "sources" | "text" | "done" | "error";
  sources?: ChatSource[];
  content?: string;
  message?: ChatMessage;
  error?: string;
}

export interface ChatStatsResponse {
  conversations: number;
  messages: number;
  total_cost: number;
  total_input_tokens: number;
  total_output_tokens: number;
  active_events: number;
}

export interface EpisodicEvent {
  id: number;
  type: string;
  topic: string;
  domain: string;
  outcome: string;
  context: string;
  confidence: number;
  source_type: string;
  source_id: number;
  superseded_by: number | null;
  created_at: string;
}

// ---------------------------------------------------------------------------
// Agent 2 Types
// ---------------------------------------------------------------------------

export interface AgentSuggestRequest {
  item_id: number;
  instructions?: string;
}

export interface AgentSuggestResponse {
  status: string;
  suggestion: AgentSuggestion | null;
  skip_reason: string | null;
  existing: boolean;
}

export interface AgentApproveResponse {
  status: string;
  id: number;
}

export interface AgentExecuteResponse {
  status: string;
  staging_path: string;
  action: string;
}

export interface AgentRejectResponse {
  status: string;
  id: number;
}

// ---------------------------------------------------------------------------
// Agent 2 Profile & Insights Types
// ---------------------------------------------------------------------------

export interface AgentProfileResponse {
  acceptance_stats: Record<string, unknown>;
  domain_stats: Record<string, unknown>;
  patterns: Record<string, unknown>;
  total_outcomes: number;
}

export interface AgentInsight {
  category: string;
  text: string;
  confidence: string;
  supporting_evidence: string;
}

export interface AgentInsightsResponse {
  insights: AgentInsight[];
  outcome_count_at_generation: number;
  patterns_hash: string;
  generation_cost_usd: number;
  generated_at: string | null;
}

// ---------------------------------------------------------------------------
// Episodic Events List Response
// ---------------------------------------------------------------------------

export interface EpisodicEventListResponse {
  count: number;
  events: EpisodicEvent[];
}

// ---------------------------------------------------------------------------
// Explorer Types
// ---------------------------------------------------------------------------

export interface ExplorerNode {
  id: string;
  label: string;
  description: string;
  node_type: "step" | "decision" | "input" | "output" | "store";
  details: string;
  related_files: string[];
  tags: string[];
}

export interface ExplorerEdge {
  source: string;
  target: string;
  label: string;
}

export interface ExplorerRefinement {
  question: string;
  scope: string;
}

export interface ExplorerRefineResponse {
  refinements: ExplorerRefinement[];
  cost_usd: number;
}

export interface ExplorerResponse {
  title: string;
  description: string;
  nodes: ExplorerNode[];
  edges: ExplorerEdge[];
  sources_used: ChatSource[];
  model_used: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
}

// ---------------------------------------------------------------------------
// Domain Metrics (Brain)
// ---------------------------------------------------------------------------

export interface DomainMetric {
  domain: string;
  item_count: number;
  avg_score: number;
  last_item_at: string | null;
}

export interface DomainMetricsResponse {
  domains: DomainMetric[];
}
