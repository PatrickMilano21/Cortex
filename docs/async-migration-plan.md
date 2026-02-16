# Async Infrastructure Migration

## Context

All 29 API endpoints are currently synchronous `def`. The user wants the app to feel responsive and wants async infrastructure for aggressive future building.

**Research conclusion**: FastAPI already runs sync `def` endpoints in a **40-thread pool** (AnyIO default `CapacityLimiter`). Converting sync endpoints to `async def` + `asyncio.to_thread()` is a lateral move — functionally identical, but with more code. The one real problem is the **chat SSE endpoint**, which holds a thread for the entire streaming duration (10-30s per message).

**Three concrete problems solved by this migration:**
1. **Thread waste**: Chat SSE sync generator holds a thread for 10-30s per stream, doing nothing between token chunks. Async frees the thread.
2. **Client disconnect leak**: Sync SSE has no mechanism to detect when the user navigates away mid-stream. The generator keeps running into the void. Async SSE enables `request.is_disconnected()` cleanup.
3. **Python 3.12 SQLite cache bug** (CPython #118172): Concurrent threads sharing a `sqlite3.Connection` can get inconsistent results due to the statement cache. Discovered during research — affects our current setup with `check_same_thread=False`.

---

## Evidence Base

| Claim | Source |
|-------|--------|
| FastAPI runs `def` endpoints in 40-thread pool automatically | [FastAPI docs](https://fastapi.tiangolo.com/async/), [AnyIO defaults](https://github.com/fastapi/fastapi/discussions/4593) |
| `asyncio.to_thread()` is identical to `def` for endpoint concurrency | [FastAPI maintainer guidance](https://fastapi.tiangolo.com/async/), [CPython #136157](https://github.com/python/cpython/issues/136157) |
| AsyncAnthropic streaming API is mirror of sync | [SDK helpers.md](https://github.com/anthropics/anthropic-sdk-python/blob/main/helpers.md), verified in installed SDK v0.79.0 |
| Python 3.12 has confirmed SQLite statement cache bug | [CPython #118172](https://github.com/python/cpython/issues/118172), [CPython #128697](https://github.com/python/cpython/issues/128697) |
| Separate connections + WAL is the production pattern | [SkyPilot](https://blog.skypilot.co/abusing-sqlite-to-handle-concurrency/), [Charles Leifer](https://charlesleifer.com/blog/multi-threaded-sqlite-without-the-operationalerrors/) |
| `pysqlite_Connection` wrapper is NOT thread-safe | CPython maintainer Erlend E. Aasland, [#128697](https://github.com/python/cpython/issues/128697) |
| `request.is_disconnected()` works for async SSE disconnect | [sse-starlette docs](https://github.com/sysid/sse-starlette), [Jason Cameron blog](https://jasoncameron.dev/posts/fastapi-cancel-on-disconnect/) |
| TestClient handles async endpoints transparently | [FastAPI async tests docs](https://fastapi.tiangolo.com/advanced/async-tests/) |
| pytest-asyncio 1.0+ requires explicit config | [Migration guide](https://thinhdanggroup.github.io/pytest-asyncio-v1-migrate/) |

---

## What Changes vs What Doesn't

| Component | Action | Why |
|-----------|--------|-----|
| Chat SSE endpoint + engine | **Convert to true async** | Thread held 10-30s; async frees it + enables disconnect detection |
| `chat/_client.py` | **Add `AsyncAnthropic` singleton** | Needed for async streaming |
| Chat DB access | **Separate `DigestDatabase` connection** | Avoids Python 3.12 cache bug + wrapper thread safety issue |
| Other 7 slow endpoints | **Keep `def`** | FastAPI's 40-thread pool handles them already |
| 21 fast DB endpoints | **Keep `def`** | Sub-ms, no issue |
| `main.py`, `mcp_server.py` | **No change** | CLI/MCP stay sync |
| Pipeline functions | **No change** | Used by CLI/MCP; making them async would require sync wrappers |
| Existing `DigestDatabase` | **Add `cached_statements=0`** | Defensive fix for Python 3.12 cache bug on shared connection |

---

## Step 1: Fix Python 3.12 SQLite Cache Bug (`data/database.py`)

**Defensive measure for the existing shared connection.** The statement cache can return inconsistent results when accessed from multiple threads (CPython #118172). Fix: disable cache on the shared connection.

In `DigestDatabase.__init__()`, change:
```python
# Before
self._conn = sqlite3.connect(str(db_path), check_same_thread=False)

# After
self._conn = sqlite3.connect(str(db_path), check_same_thread=False, cached_statements=0)
```

This is a one-line defensive fix that protects against a confirmed Python 3.12 bug. Performance impact is negligible (our queries are simple, cache benefit is minimal).

---

## Step 2: Separate Chat DB Connection

Create a second `DigestDatabase` instance for the chat async path. Store on `app.state.chat_db`.

### `api/app.py` — lifespan:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = DigestDatabase(DB_PATH)
    app.state.chat_db = DigestDatabase(DB_PATH)  # Separate connection for async chat
    app.state.profile_manager = None
    if PROFILE_JSON.exists():
        try:
            from profile.profile_manager import ProfileManager
            app.state.profile_manager = ProfileManager()
        except Exception as e:
            import traceback
            print(f"[WARN] ProfileManager failed to load: {e}")
            traceback.print_exc()
    yield
    app.state.db.close()
    app.state.chat_db.close()
```

**Why this is safe**: WAL mode (already configured) supports concurrent readers and serializes writers at the database file level. Two `DigestDatabase` instances pointing at the same file work correctly — each has its own Python `sqlite3.Connection` with its own statement cache and internal state. No shared wrapper state = no race conditions.

### `api/chat_api.py` — use `chat_db`:

```python
def _chat_db(request: Request) -> DigestDatabase:
    return request.app.state.chat_db
```

The chat SSE endpoint and end_conversation endpoint use `_chat_db()` instead of `_db()`.

---

## Step 3: Shared Async Client (`chat/_client.py`)

Add `get_async_client()` alongside existing `get_client()`:

```python
_async_client: anthropic.AsyncAnthropic | None = None

def get_async_client() -> anthropic.AsyncAnthropic:
    """Return the module-level async Anthropic client, creating it if needed."""
    global _async_client
    if _async_client is None:
        _async_client = anthropic.AsyncAnthropic(
            api_key=ANTHROPIC_API_KEY,
            timeout=120.0,
            max_retries=1,
        )
    return _async_client
```

Existing `get_client()` stays for sync callers (`chat/memory.py` used by `end_conversation`).

---

## Step 4: Convert `chat/engine.py` to Async

### `chat_stream()` → `async def` returning `AsyncGenerator`

Key changes (line-by-line mapping from current sync code):

| Line | Before (sync) | After (async) |
|------|--------------|---------------|
| Import | `from typing import Generator` | `from typing import AsyncGenerator` |
| Import | `from chat._client import get_client` | `from chat._client import get_async_client` |
| New import | — | `import asyncio` |
| Signature | `def chat_stream(...) -> Generator[dict, None, None]:` | `async def chat_stream(...) -> AsyncGenerator[dict, None]:` |
| DB write (user msg) | `user_msg_id = db.save_message(...)` | `user_msg_id = await asyncio.to_thread(db.save_message, ...)` |
| Client | `client = _get_client()` | `client = get_async_client()` |
| Stream context | `with client.messages.stream(...) as stream:` | `async with client.messages.stream(...) as stream:` |
| Text iteration | `for text in stream.text_stream:` | `async for text in stream.text_stream:` |
| Final message | `final = stream.get_final_message()` | `final = await stream.get_final_message()` |
| DB write (assistant msg) | `assistant_msg_id = db.save_message(...)` | `assistant_msg_id = await asyncio.to_thread(db.save_message, ...)` |

DB **reads** (`db.get_conversation_messages()`, `retrieve_sources()`) stay sync — they're sub-ms and the event loop blocking is negligible.

DB **writes** (`db.save_message()` x2) use `asyncio.to_thread()` — these touch the separate `chat_db` connection, keeping it off the event loop thread and avoiding any threading conflict.

### `chat_sync()` → `async def`

```python
async def chat_sync(...) -> dict:
    """Non-streaming chat — collects all events from the async stream."""
    result = {"sources": [], "message": None, "error": None}
    async for event in chat_stream(...):
        if event["type"] == "sources":
            result["sources"] = event["sources"]
        elif event["type"] == "done":
            result["message"] = event["message"]
        elif event["type"] == "error":
            result["error"] = event["error"]
    return result
```

---

## Step 5: Convert Chat API Endpoints (`api/chat_api.py`)

### `POST /api/chat/chat` → `async def`

```python
@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    from chat.engine import chat_stream
    from chat.memory import end_conversation

    db = _db(request)        # Main DB for reads
    chat_db = _chat_db(request)  # Chat DB for writes
    pm = request.app.state.profile_manager

    # Auto-end previous conversation (sync Haiku call — run in thread)
    if body.conversation_id is None:
        convs = db.list_conversations(limit=1)
        if (convs and convs[0]["message_count"] > 0
                and not convs[0].get("summary")
                and convs[0]["id"] not in _streaming_conversations):
            cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
            await asyncio.to_thread(
                end_conversation, convs[0]["id"], db, cost_tracker=cost_tracker
            )

    # Create or reuse conversation
    if body.conversation_id is not None:
        conv = db.get_conversation(body.conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation_id = body.conversation_id
    else:
        conversation_id = chat_db.create_conversation(body.message[:80], body.model)

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    stats = db.get_chat_stats()
    cost_tracker.total_cost = stats.get("total_cost", 0.0)

    async def event_generator():
        _streaming_conversations.add(conversation_id)
        try:
            async for event in chat_stream(
                conversation_id, body.message, chat_db,
                profile_manager=pm,
                model=body.model,
                cost_tracker=cost_tracker,
            ):
                # Client disconnect check
                if await request.is_disconnected():
                    break
                event_type = event.get("type", "text")
                data = json.dumps(event)
                yield f"event: {event_type}\ndata: {data}\n\n"
        finally:
            _streaming_conversations.discard(conversation_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Conversation-Id": str(conversation_id),
        },
    )
```

Key additions:
- `async for` consumes the async generator
- `await request.is_disconnected()` — proper client disconnect detection (new, not in current code)
- `chat_db` used for DB writes, `db` for reads

### `POST /api/chat/conversations/{id}/end` → `async def`

```python
@router.post("/conversations/{conversation_id}/end", response_model=EndConversationResponse)
async def end_conversation_endpoint(request: Request, conversation_id: int):
    from chat.memory import end_conversation

    db = _db(request)
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    summary = await asyncio.to_thread(
        end_conversation, conversation_id, db, cost_tracker=cost_tracker
    )

    return EndConversationResponse(
        status="summarized" if summary else "ended",
        summary=summary,
    )
```

---

## Step 6: Install `pytest-asyncio` + Configure

```bash
pip install pytest-asyncio
```

Add to `pyproject.toml` (or create `pytest.ini`):
```ini
[tool:pytest]
asyncio_mode = auto
```

With `asyncio_mode = auto`, async test functions are auto-detected without needing `@pytest.mark.asyncio` on each one.

---

## Step 7: Update Tests (`tests/test_chat.py`)

### New async mock factory

Replace the existing `_make_mock_stream()` (sync) with an async version:

```python
def _make_async_mock_stream(self, texts, input_tokens=100, output_tokens=50, stop_reason="end_turn"):
    """Create a mock for AsyncAnthropic's messages.stream() async context manager."""
    # The stream object (what __aenter__ returns)
    mock_stream = MagicMock()

    # async for text in stream.text_stream
    mock_stream.text_stream.__aiter__.return_value = iter(texts)

    # await stream.get_final_message()
    final_msg = MagicMock()
    final_msg.usage.input_tokens = input_tokens
    final_msg.usage.output_tokens = output_tokens
    final_msg.stop_reason = stop_reason
    mock_stream.get_final_message = AsyncMock(return_value=final_msg)

    # async with client.messages.stream(...)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=mock_stream)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm
```

**Source**: Pattern verified against Anthropic SDK source code + [Python mock examples](https://docs.python.org/3/library/unittest.mock-examples.html).

### Test conversion pattern

```python
# Before (sync)
def test_chat_stream_yields_sources(self, ...):
    events = list(chat_stream(...))
    assert events[0]["type"] == "sources"

# After (async)
async def test_chat_stream_yields_sources(self, ...):
    events = []
    async for event in chat_stream(...):
        events.append(event)
    assert events[0]["type"] == "sources"
```

### What changes:
- Tests calling `chat_stream()` directly → `async def` + `async for`
- Mock factory → async version (above)
- Patch target → `chat.engine.get_async_client` instead of `chat.engine._get_client`
- DB writes are now async → mock DB fixture may need minor updates for `to_thread` wrapping

### What does NOT change:
- `tests/test_chat_api.py` — `TestClient` handles async endpoints transparently. These stay sync `def` tests.
- All other test files — completely unaffected

**Critical gotcha**: Do NOT use `TestClient` inside `async def` tests. TestClient creates its own event loop. Keep API tests as sync `def` tests with `TestClient`.

---

## Step 8: Documentation Updates

- **`CLAUDE.md`**: Note chat SSE uses AsyncAnthropic, separate chat DB connection, `cached_statements=0`
- **`MEMORY.md`**: Update architecture summary

---

## Critical Files

| File | Action | Risk |
|------|--------|------|
| `data/database.py` | Add `cached_statements=0` to connection init | Low — one-line defensive fix |
| `chat/_client.py` | Add `get_async_client()` | Low — additive only |
| `chat/engine.py` | `chat_stream()` → async generator, `chat_sync()` → async | Medium — core chat flow |
| `api/app.py` | Add `chat_db` to lifespan | Low — additive |
| `api/chat_api.py` | SSE endpoint → async, end_conversation → async, use `chat_db` | Medium — chat API |
| `tests/test_chat.py` | Async mock factory + async test functions | Medium — test framework |
| `tests/test_chat_api.py` | Likely no changes (TestClient handles async) | Low |
| `CLAUDE.md` | Doc update | None |

**NOT modified** (13 files): `main.py`, `mcp_server.py`, `api/agent_api.py`, `summarize/summarizer.py`, `profile/relevance_scorer.py`, `dossier/dossier_generator.py`, `novelty/novelty_scorer.py`, `agent/suggester.py`, `agent/memory.py`, `config.py`, `tests/test_agent.py`, `tests/test_agent_api.py`, `chat/memory.py`

---

## Implementation Order

1. `pip install pytest-asyncio` + configure `pyproject.toml`
2. `data/database.py` — add `cached_statements=0` (defensive fix, standalone)
3. `chat/_client.py` — add `get_async_client()` (additive, breaks nothing)
4. `api/app.py` — add `chat_db` to lifespan (additive, breaks nothing)
5. `chat/engine.py` — convert `chat_stream()` + `chat_sync()` to async
6. `tests/test_chat.py` — update chat stream tests for async
7. Run chat tests → verify they pass
8. `api/chat_api.py` — convert SSE endpoint + end_conversation to async, use `chat_db`
9. Run full test suite → all 664 tests pass
10. `CLAUDE.md` + `MEMORY.md` — doc updates

---

## Verification

1. `python -m pytest tests/ -v` — all 664+ tests pass
2. Start API (`python -m api.app`) — server starts without errors
3. **Chat streaming**: Send a message → response streams correctly via SSE
4. **Disconnect test**: Start a chat stream, close the browser tab → server detects disconnect, stops generating
5. **Concurrent test**: While chat is streaming, `GET /api/items` responds instantly
6. **All non-chat endpoints**: Work exactly as before (no changes to them)
7. **End conversation**: Manually end a conversation → summary generated correctly
8. **Agent endpoints**: Approve/reject/suggest still work correctly (fully unchanged)

---

## Future Improvements (Enabled By This Infrastructure)

1. **Background processing for `POST /api/process`**: Use FastAPI's `BackgroundTasks` to return 202 Accepted immediately, then run pipeline in background. UX improvement, not async concern. Requires frontend polling/SSE.

2. **Parallel LLM calls in pipeline**: Convert pipeline functions to async + `asyncio.gather()` for ~3x speedup. Requires sync wrappers for CLI/MCP.

3. **Multiple concurrent chat streams**: Already works with the async generator pattern — no thread consumed per stream.

4. **Thread pool tuning**: If needed, adjust AnyIO's `CapacityLimiter` for sync endpoints:
   ```python
   import anyio
   anyio.from_thread.configure(limiter=anyio.CapacityLimiter(64))
   ```

---

## Cost

- No API cost changes (same LLM calls)
- Dev dependency: `pytest-asyncio`
- No new runtime dependencies (`AsyncAnthropic` in installed `anthropic` v0.79.0, `asyncio` is stdlib)
- One extra SQLite connection (negligible memory, WAL mode handles concurrency)
