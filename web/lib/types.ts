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
  relevance: string;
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
