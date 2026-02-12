# Chat with Digest — Architecture & Implementation Record

## What This Is

A conversational interface for ImportantDigest that lets Patrick ask questions about his digest items, profile documents, and past conversations. The system retrieves relevant context from three existing data stores (FTS5 digest index, vector store profile chunks, conversation summaries), injects it into a structured prompt, and streams a response via Claude.

The underlying memory architecture has 4 layers, each with a distinct job:

1. **Short-term** — the current conversation's messages
2. **Episodic** — summaries of past conversations (auto-generated when a conversation ends)
3. **Semantic** — retrieval from digest items, profile docs, and conversation summaries
4. **Procedural** — explicit system rules that govern behavior (never LLM-modified)

## Why This Architecture

### Why 4 layers instead of "just chat"

A plain chatbot forgets everything between sessions. The 4-layer design gives the system progressively deeper memory:

- **Layer 1** keeps the conversation coherent within a session (sliding window of 20 messages).
- **Layer 2** preserves what was discussed across sessions without keeping every message forever. Haiku generates a structured summary (topics, outcomes, follow-ups) when a conversation ends with 4+ messages. These summaries are FTS5-searchable, so the system can recall "we talked about momentum strategies last week" without storing the full transcript.
- **Layer 3** is where the real value lives — and it was already built. The vector store has ~792 chunks from ALL_FILES, the digest DB has 50+ scored items with full-text search, and conversation summaries get indexed into their own FTS5 table. The retriever is a thin function (~50 lines) that queries all three stores and formats results as numbered sources for citation.
- **Layer 4** prevents drift. Without explicit rules, the system would gradually lose consistency — changing how it cites sources, making trade recommendations it shouldn't, or fabricating items. `procedural.json` is cached by file mtime and injected into every prompt. It can only be changed by editing the file, never by the LLM itself.

### Why summaries first, not episodic events

The plan originally called for Haiku to extract structured "episodic events" (preferences, insights, corrections) from each conversation. We built the table and all the CRUD methods, but deliberately left extraction turned off.

The reason: summaries are factual (what was discussed), events are interpretive (what it means). Bad summaries are obvious — you read them and they're wrong. Bad events compound silently — the system "learns" that Patrick prefers X when he actually said Y, and that bad inference gets fed into future prompts. Agent 2's memory works because actions are explicit (approve/reject). Chat events would be inferred from natural language, which is fundamentally less reliable.

The table exists. The API exists. When there are enough real conversations to understand what good extraction looks like, it can be turned on without any schema changes.

### Why streaming via SSE

The alternative was to wait for the full response and return it as JSON. SSE was chosen because:

- Chat responses can be long (4096 max tokens). Waiting 5-10 seconds for a full response feels broken.
- The frontend renders tokens as they arrive, which gives immediate feedback.
- Sources are sent as a separate SSE event before the text starts, so the UI can show "5 sources retrieved" while the response streams.
- Error events can be sent mid-stream if something fails.

The SSE format is simple: `event: {type}\ndata: {json}\n\n`. Three event types: `sources` (before streaming), `text` (each chunk), `done` (final message with token counts and cost).

### Why Haiku as default, Sonnet as toggle

Haiku is ~$0.002/turn. Sonnet is ~$0.02/turn — 10x more expensive. For most questions ("what did I save about X?", "summarize my trading items"), Haiku is sufficient. The model toggle lets Patrick switch to Sonnet when he wants deeper analysis, cross-domain connections, or more nuanced reasoning. The toggle is per-session, not per-message.

### Why no reranking, no multi-stage retrieval

At personal scale (50 items, 792 chunks, <50 conversations), simple top-K from FTS5 and hybrid vector search is more than adequate. Reranking models add latency, complexity, and cost without meaningful quality improvement at this scale. If the corpus grows 10x, reranking becomes worth revisiting.

## What Was Built

### Backend (Python)

**`chat/schemas.py`** — Pydantic models for all 4 layers. `ConversationSummary` (topics, outcomes, follow-ups, summary text), `EpisodicEvent` (type, topic, domain, outcome, confidence), `ChatSource` (numbered citation), `ProceduralConfig` (system rules with nested models for answer policies, domain rules, safety constraints, exploration policy, retrieval config). All validated on load.

**`chat/procedural.json`** — Layer 4 config. Five sections:
- `answer_policies`: technical detail level, numbered inline citations, "actively contribute analysis, don't just retrieve"
- `domain_rules`: no trade recommendations, include code examples for engineering, positioning not generic tips for career
- `safety_constraints`: no fabrication, label sources vs analysis, never self-modify rules
- `exploration_policy`: cross-domain connections, challenge assumptions, new topics = growth not noise
- `retrieval_config`: 5 digest items, 5 profile chunks, 3 conversation summaries, 20-message window

**`chat/retriever.py`** — Layer 3 semantic memory. One function `retrieve_sources()` that calls three existing search methods:
1. `db.search(query, limit=5)` → digest items via FTS5
2. `profile_manager.search(query, n_results=5)` → profile chunks via vector store
3. `db.search_conversation_summaries(query, limit=3)` → past conversation summaries via FTS5

Results are formatted as numbered `ChatSource` objects for citation: `[1] (Digest #42) "AI Capex Surge" — Score: 8/10`.

**`chat/engine.py`** — Streaming chat engine. Prompt assembly order: system rules → profile summary → retrieved sources → conversation history → user message. Sources are injected in `<retrieved_sources>` tags in the user message (not system prompt) to keep them close to the question. Uses `client.messages.stream()` for SSE via a module-level client singleton. Procedural config is cached by file mtime. Pre-stream errors (config, DB, retrieval) are wrapped in try/except and yield error events. Budget is checked before the API call. Cost is tracked even on partial stream failure via a `stream_error` flag. String concatenation uses `list.append()` + `"".join()`. Model is validated at the top of `chat_stream()`. Also provides `chat_sync()` for non-streaming use in tests.

**`chat/memory.py`** — Layer 2 episodic memory. `end_conversation()` checks if the conversation has 4+ messages, then asks Haiku to generate a `ConversationSummary`. The prompt requests max 5 topics, 5 outcomes, 3 follow-ups, and a 300-char summary, but schema validation is lenient (no list length caps, summary_text max 500 chars) to avoid silent rejection when the LLM overshoots. Markdown fence stripping uses regex (`re.search` with `re.DOTALL`) to handle `json` tags and trailing whitespace. Uses a module-level client singleton. Errors are logged via `logging.warning()`. If Haiku returns garbage, the summary is skipped — messages are preserved regardless.

**`chat/eval.py`** — Citation quality evaluation. `evaluate_response(response, sources_used)` counts `[N]` citations in the response, checks for "From my analysis" labeling, and estimates uncited factual claims. Returns citation_count, source_count, citation_rate, has_model_label, uncited_claims. Pure Python, no API calls, no DB dependency.

**`data/database.py`** — `PRAGMA foreign_keys = ON` enforced. 4 new tables + ~15 new methods:
- `chat_conversations`: id, title, model, metadata, summary, message_count, timestamps
- `chat_messages`: id, conversation_id, role, content, sources_used (JSON), model_used, cost, tokens, timestamp. Indexed on conversation_id. FK with `ON DELETE CASCADE`.
- `episodic_events`: id, type, topic, domain, outcome, context, confidence, source info, superseded_by. FTS5 index on topic/outcome/context with insert/update/delete triggers.
- `chat_conversations_fts`: FTS5 virtual table on conversation title + summary, with insert/update/delete triggers.

Methods follow existing patterns: `create_conversation`, `get_conversation`, `list_conversations` (by id DESC for reliable ordering), `update_conversation`, `delete_conversation` (cascades messages), `save_message` (increments message_count), `get_conversation_messages` (SELECT ... ORDER BY id DESC LIMIT N, reversed in Python), `save_episodic_event`, `search_episodic_events` (FTS5), `list_episodic_events`, `delete_episodic_event`, `supersede_episodic_event`, `search_conversation_summaries` (FTS5), `get_chat_stats`.

**`api/chat_api.py`** — FastAPI router at `/api/chat/`. 7 endpoints:
- `POST /chat` — SSE streaming chat. Creates conversation if none specified. Auto-ends previous conversation.
- `GET /conversations` — list (newest first)
- `GET /conversations/{id}` — single conversation
- `GET /conversations/{id}/messages` — message list with limit
- `DELETE /conversations/{id}` — delete + cascade messages
- `POST /conversations/{id}/end` — end conversation, trigger summary
- `GET /events` — list episodic events (with type/domain filters)
- `DELETE /events/{id}` — delete event
- `GET /stats` — conversation count, message count, total cost, active events

**`config.py`** — 3 chat constants: `CHAT_SUMMARY_THRESHOLD=4`, `CHAT_DEFAULT_MODEL="haiku"`, `CHAT_PROCEDURAL_PATH`. Conversation window size lives in `procedural.json` (`retrieval_config.conversation_window=20`).

### Frontend (Next.js)

**`web/app/dashboard/chat/page.tsx`** — Full chat page. Conversation sidebar on left, message area on right. Model toggle (Haiku/Sonnet) in header, syncs on conversation switch. Scroll-lock (auto-scroll only when near bottom). "Thinking..." indicator between send and first token. Stop button during streaming. Dismissable error messages. Handles "Ask about this" deep links from Browse page (fetches item title, prepends to query). New conversation button. Auto-ends previous conversation when starting new one.

**`web/hooks/use-chat.ts`** — SSE streaming hook. `useChatStream()` returns messages, sources, isStreaming, streamingContent, error, sendMessage, clearError, abort. Manages EventSource parsing, abort controller for cancellation, optimistic user message display. Reads `X-Conversation-Id` header from SSE response for new conversation tracking. Cleans up AbortController on unmount. Releases ReadableStream reader in finally block.

**`web/components/chat-message.tsx`** — Message bubble. User messages right-aligned with blue background. Assistant messages left-aligned with Bot icon and muted background. Shows cost/model/tokens for assistant messages. Animated cursor during streaming.

**`web/components/chat-input.tsx`** — Auto-resizing textarea. Enter to send, Shift+Enter for newline. Disabled during streaming. Send button with icon.

**`web/components/chat-sources.tsx`** — Expandable panel showing retrieved sources. Each source has a colored badge by type (blue=digest, green=profile, purple=conversation), icon, title, and snippet. Shows count when collapsed.

**`web/components/conversation-sidebar.tsx`** — Scrollable list of past conversations. Shows title (truncated), message count, delete button on hover. Active conversation highlighted. New conversation button in header.

**`web/components/model-toggle.tsx`** — Two-button toggle between Haiku and Sonnet. Active model highlighted.

**`web/components/nav-sidebar.tsx`** — Added Chat tab with MessageSquare icon between Upload and Agent.

**`web/components/item-detail-panel.tsx`** — Added "Ask about this" button next to "Send to Agent 2". Navigates to chat page with pre-filled query about the item.

**`web/lib/types.ts`** — Added TypeScript types: ChatMessage, ChatSource, Conversation, ConversationSummary, ConversationListResponse, MessageListResponse, ChatRequest, ChatSSEEvent, ChatStatsResponse, EpisodicEvent.

**`web/hooks/use-digest.ts`** — Added SWR hooks: useConversations, useConversation, useConversationMessages, useChatStats, useDeleteConversation, useEndConversation.

### Tests

**`tests/test_chat.py`** — 66 tests across all layers:
- Schema validation (ProceduralConfig, ConversationSummary, EpisodicEvent, ChatSource, ChatMessage, Conversation)
- Conversation DB methods (create, get, list, update, delete, title truncation)
- Message DB methods (save, get, ordering, window limit, sources, count increment)
- Episodic events DB (save, list, filter by type/domain, delete, supersede, FTS5 search)
- Conversation summary FTS (search, no results, empty query)
- Chat stats (empty, with data)
- Retriever (digest sources, profile sources, conversation summaries, empty query, no results, format sources)
- Engine (load config, build system prompt, build messages with/without sources)
- **Engine streaming** (chat_stream with mocked Anthropic SDK — sources/text/done event sequence, error events, model validation, budget exhaustion, sonnet path)
- **Engine sync** (chat_sync event aggregation)
- Memory (summary generation via mocked Haiku, below threshold, nonexistent, already summarized)
- **Memory edge cases** (markdown fences with trailing whitespace, invalid JSON, excess topics, exact threshold boundary)
- Eval (citations, no citations, no sources, uncited claims, model label variants)

**`tests/test_chat_api.py`** — 26 tests for all API endpoints:
- Conversation CRUD (list, get, delete, not found)
- Messages (get, not found, limit)
- End conversation (with summary, below threshold, not found)
- Chat SSE (creates conversation, uses existing, not found)
- **SSE event format** (verify `event: type\ndata: json\n\n` wire format)
- **Auto-end** (new conversation auto-ends previous with summary)
- **Model validation** (invalid model string returns 422)
- **Boundary threshold** (exactly CHAT_SUMMARY_THRESHOLD messages triggers summary)
- Episodic events (list, filter, delete, not found)
- Stats (empty, with data)

**Total: 620 tests passing** (was 532 before chat, 606 after initial implementation, 620 after audit fixes).

## What's NOT Built Yet

- **Episodic event auto-extraction**: Table and API exist, but no Haiku call to extract events from conversations. Waiting for real conversation data to guide the extraction prompt.
- **Conversation summary embedding**: Summaries are FTS5-searchable but not embedded in the vector store. FTS5 is sufficient at current scale.
- **Behavioral stats table**: The original plan included a `chat_behavioral_stats` table for tracking topic frequency, model usage, etc. Deferred — the stats endpoint computes from raw data, which is simpler and always fresh.
- **Eval logging to DB**: `eval.py` returns metrics but doesn't persist them. Add a table when there are enough conversations to analyze trends.

## Post-Implementation Audit (2026-02-11)

7 parallel deep-dive audits found 33 actionable issues. 26 fixed, 7 intentionally skipped as accepted risks for a personal tool.

**Critical fixes (Tier 1)**: CORS `expose_headers` for multi-turn chat, `PRAGMA foreign_keys = ON` + `ON DELETE CASCADE`, abort on conversation switch.

**Reliability fixes (Tier 2)**: Haiku pricing corrected (was Haiku 3.5 pricing), budget enforcement added, partial stream cost tracking, pre-stream error wrapping, deep link item context, stop button, loading indicator, episodic FTS update trigger.

**Robustness hardening (Tier 3)**: Client singletons (engine + memory), config caching by mtime, dead `CHAT_WINDOW_SIZE` constant removed, retriever exception logging, eval.py unused `db` param removed, scroll-lock, dismissable errors, unmount cleanup, model toggle sync, `Literal` role type, model validation at API + engine, string concat optimization, reader release in finally, SWR `revalidateOnFocus` disabled.

**Accepted risks**: Orphaned user messages on stream failure (harmless data), failed optimistic message cleanup (rare), no client disconnect detection (bounded by max_tokens), auto-end race condition (existing guard sufficient), message_count concurrency (CPython GIL), limit=0 behavior (document-only).

**Test coverage**: 14 new tests added, covering `chat_stream()` (previously zero direct tests), `chat_sync()`, error paths, boundary conditions, SSE wire format, auto-end, and model validation.

## Design Decisions Log

| Decision | Choice | Reasoning |
|----------|--------|-----------|
| Message ordering | ORDER BY id DESC | `created_at` has identical timestamps for rapid inserts in tests. id is monotonically increasing and deterministic. |
| Conversation list ordering | ORDER BY id DESC | Same reason — newest first by insertion order. |
| Summary threshold | 4+ messages | Short Q&As (2-3 messages) don't contain enough substance for a useful summary. |
| Sources in user message, not system | `<retrieved_sources>` in user content | Keeps sources close to the question for better grounding. System prompt has rules + profile. |
| No intent classification | Skipped | The original plan called for keyword-based intent classification to vary retrieval strategy. In practice, sending the same query to all three stores is simpler and works well at personal scale. |
| FTS5 for conversation summaries | New virtual table with triggers | Enables cross-conversation recall ("what did we discuss about trading?") without vector embedding overhead. |
| Auto-end previous conversation | On new conversation creation | Prevents orphaned conversations that never get summarized. The API auto-ends the most recent conversation if it has messages but no summary. |
| Conversation isolation | Each conversation is its own container | No context bleed between conversations. Cross-conversation intelligence comes from Layer 2 (summaries via FTS5) and Layer 3 (semantic search). |
