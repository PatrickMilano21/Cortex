"""FastAPI REST API for ImportantDigest.

Exposes search, list, get, delete, stats, and process endpoints
backed by the same DigestDatabase and pipeline used by main.py.

Run:
    python -m api.app
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config import DB_PATH, PROFILE_JSON, SESSION_BUDGET_USD
from data.database import DigestDatabase
from ingest.input_scanner import collect_from_url, collect_from_text
from main import process_item, slugify, validate_extraction
from summarize.summarizer import summarize_content
from summarize.cost_tracker import CostTracker
from profile.relevance_scorer import score_relevance


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class DigestItem(BaseModel):
    id: int
    url: str | None = None
    content_type: str = ""
    title: str = ""
    summary: str = ""
    takeaways: list[str] = []
    tags: list[str] = []
    relevance_score: int = 0
    relevance_priority: str = ""
    relevance_reason: str = ""
    relevance_domains: list[str] = []
    project_connections: list[dict] = []
    trend_signal: str = ""
    dossier_file: str = ""
    source_file: str = ""
    markdown_file: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    created_at: str | None = None
    novelty_score: int = 0
    new_topics: list[str] = []
    novelty_reason: str = ""


class DigestItemDetail(DigestItem):
    extracted_text: str = ""


class ProcessRequest(BaseModel):
    url: str | None = None
    text: str | None = None


class SearchResponse(BaseModel):
    query: str
    count: int
    items: list[DigestItem]


class ListResponse(BaseModel):
    count: int
    items: list[DigestItem]


class StatsResponse(BaseModel):
    total: int
    must_reads: int
    mid_score: int
    low_score: int
    unscored: int
    total_cost: float
    total_input_tokens: int
    total_output_tokens: int


class ProcessResponse(BaseModel):
    id: int
    title: str
    relevance_score: int
    relevance_priority: str
    markdown_file: str
    cost: float
    novelty_score: int = 0
    new_topics: list[str] = []


class DeleteResponse(BaseModel):
    deleted: bool
    id: int


class ProfileResponse(BaseModel):
    profile: dict
    chunk_count: int


class TopicSuggestion(BaseModel):
    id: int
    topic: str
    item_count: int
    item_ids: list[int] = []
    status: str
    first_seen: str | None = None
    last_seen: str | None = None


class SuggestionsResponse(BaseModel):
    count: int
    suggestions: list[TopicSuggestion]


# ---------------------------------------------------------------------------
# App lifespan — init/close DB + optional ProfileManager
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = DigestDatabase(DB_PATH)
    app.state.chat_db = DigestDatabase(DB_PATH)  # Separate connection for async chat
    app.state.cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    app.state.profile_manager = None
    if PROFILE_JSON.exists():
        try:
            from profile.profile_manager import ProfileManager
            app.state.profile_manager = ProfileManager()
        except Exception as e:
            logger.warning("ProfileManager failed to load: %s", e, exc_info=True)
    yield
    app.state.db.close()
    app.state.chat_db.close()


app = FastAPI(title="ImportantDigest", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Conversation-Id"],
)

# Mount Agent 2 router
from api.agent_api import router as agent_router
app.include_router(agent_router)

# Mount Chat router
from api.chat_api import router as chat_router
app.include_router(chat_router)

# Mount Explorer router
from api.explorer_api import router as explorer_router
app.include_router(explorer_router)


# ---------------------------------------------------------------------------
# Helper to get DB from request
# ---------------------------------------------------------------------------

def _db(request: Request) -> DigestDatabase:
    return request.app.state.db


def _strip_extracted_text(row: dict) -> dict:
    """Return a copy of the row dict without extracted_text."""
    return {k: v for k, v in row.items() if k != "extracted_text"}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/search", response_model=SearchResponse)
def search(request: Request, q: str = Query(...), limit: int = Query(20, ge=1, le=200)):
    db = _db(request)
    rows = db.search(q, limit=limit)
    items = [DigestItem(**_strip_extracted_text(r)) for r in rows]
    return SearchResponse(query=q, count=len(items), items=items)


@app.get("/api/items", response_model=ListResponse)
def list_items(
    request: Request,
    min_score: int | None = Query(None, ge=0, le=10),
    priority: str | None = Query(None),
    domain: str | None = Query(None),
    since: str | None = Query(None),
    until: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
):
    db = _db(request)
    rows = db.list_items(
        min_score=min_score, priority=priority, domain=domain,
        since=since, until=until, limit=limit,
    )
    items = [DigestItem(**_strip_extracted_text(r)) for r in rows]
    return ListResponse(count=len(items), items=items)


@app.get("/api/items/{item_id}", response_model=DigestItemDetail)
def get_item(request: Request, item_id: int):
    db = _db(request)
    row = db.get_by_id(item_id)
    if not row:
        raise HTTPException(status_code=404, detail="Item not found")
    return DigestItemDetail(**row)


@app.delete("/api/items/{item_id}", response_model=DeleteResponse)
def delete_item(request: Request, item_id: int):
    db = _db(request)
    deleted = db.delete_item(item_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Item not found")
    return DeleteResponse(deleted=True, id=item_id)


@app.get("/api/stats", response_model=StatsResponse)
def stats(request: Request):
    db = _db(request)
    total = db.count()
    if total == 0:
        return StatsResponse(
            total=0, must_reads=0, mid_score=0, low_score=0,
            unscored=0, total_cost=0.0,
            total_input_tokens=0, total_output_tokens=0,
        )
    row = db._conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN relevance_score >= 8 THEN 1 ELSE 0 END) as must_reads,
            SUM(CASE WHEN relevance_score BETWEEN 5 AND 7 THEN 1 ELSE 0 END) as mid_score,
            SUM(CASE WHEN relevance_score BETWEEN 1 AND 4 THEN 1 ELSE 0 END) as low_score,
            SUM(CASE WHEN relevance_score = 0 THEN 1 ELSE 0 END) as unscored,
            ROUND(SUM(cost), 4) as total_cost,
            SUM(input_tokens) as total_input,
            SUM(output_tokens) as total_output
        FROM items
    """).fetchone()
    return StatsResponse(
        total=row["total"],
        must_reads=row["must_reads"],
        mid_score=row["mid_score"],
        low_score=row["low_score"],
        unscored=row["unscored"],
        total_cost=row["total_cost"] or 0.0,
        total_input_tokens=row["total_input"] or 0,
        total_output_tokens=row["total_output"] or 0,
    )


@app.get("/api/profile", response_model=ProfileResponse)
def profile(request: Request):
    pm = request.app.state.profile_manager
    if not pm:
        raise HTTPException(status_code=503, detail="Profile not loaded")
    chunk_count = pm.collection.count()
    return ProfileResponse(profile=pm.profile, chunk_count=chunk_count)


@app.get("/api/suggestions", response_model=SuggestionsResponse)
def list_suggestions(
    request: Request,
    status: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
):
    db = _db(request)
    rows = db.list_topic_suggestions(status=status, limit=limit)
    suggestions = [TopicSuggestion(**r) for r in rows]
    return SuggestionsResponse(count=len(suggestions), suggestions=suggestions)


@app.post("/api/suggestions/{topic}/accept")
def accept_suggestion(request: Request, topic: str):
    db = _db(request)
    existing = db.get_topic_suggestion(topic)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Topic '{topic}' not found")
    db.update_topic_status(topic, "accepted")
    # Add to profile interest_tags.high if profile manager available
    pm = request.app.state.profile_manager
    if pm:
        try:
            high_tags = pm.profile.get("interest_tags", {}).get("high", [])
            if topic not in high_tags:
                high_tags.append(topic)
                pm.profile.setdefault("interest_tags", {})["high"] = high_tags
                # Persist to profile.json
                import json
                profile_path = pm.profile_path
                profile_path.write_text(json.dumps(pm.profile, indent=2), encoding="utf-8")
        except Exception:
            pass
    return {"status": "accepted", "topic": topic}


@app.post("/api/suggestions/{topic}/dismiss")
def dismiss_suggestion(request: Request, topic: str):
    db = _db(request)
    existing = db.get_topic_suggestion(topic)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Topic '{topic}' not found")
    db.update_topic_status(topic, "dismissed")
    return {"status": "dismissed", "topic": topic}


@app.get("/api/brain/domain-metrics")
def domain_metrics(request: Request):
    db = _db(request)
    metrics = db.get_domain_metrics()
    return {"domains": metrics}


@app.post("/api/process", response_model=ProcessResponse)
def process(request: Request, body: ProcessRequest):
    if not body.url and not body.text:
        raise HTTPException(status_code=422, detail="Provide url or text")

    db = _db(request)

    # Dedup check
    if body.url and db.is_processed(body.url):
        raise HTTPException(status_code=409, detail="URL already processed")

    # Collect item
    if body.url:
        items = collect_from_url(body.url)
    else:
        items = collect_from_text(body.text)

    if not items:
        raise HTTPException(status_code=422, detail="Could not collect item")

    item = items[0]

    try:
        # Extract content
        item = process_item(item)

        # Gate 1: Pre-summarization quality check
        is_valid, fail_reason = validate_extraction(item)
        if not is_valid:
            raise HTTPException(status_code=422, detail=f"Quality gate: {fail_reason}")

        # Summarize (Call 1 — no profile)
        cost_tracker = request.app.state.cost_tracker
        pre_cost_count = len(cost_tracker.items)

        summary = summarize_content(
            text=item.get("extracted_text", ""),
            source_url=item.get("url", ""),
            content_type=str(item.get("type", "")),
            cost_tracker=cost_tracker,
        )

        if summary.get("skipped"):
            raise HTTPException(status_code=422, detail="Item skipped due to cost guardrails")

        # Gate 2: Post-summarization — skip Calls 2+3 if summary is unusable
        summary_usable = (
            summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
            and bool(summary.get("summary"))
        )

        # Score relevance (Call 2 — profile + sanitized summary)
        relevance = None
        pm = request.app.state.profile_manager
        if pm and summary_usable:
            relevance = score_relevance(summary, pm, cost_tracker)

        # Gate 3: Skip Calls 3+4 if content is clearly irrelevant (score <= 3)
        relevance_score = relevance.get("score", 0) if relevance else 0
        worth_analyzing = summary_usable and relevance_score > 3

        # Analyze connections (Call 3 — only with profile + relevant content)
        from dossier.dossier_generator import analyze_connections
        connections = None
        if pm and worth_analyzing:
            connections = analyze_connections(summary, relevance, pm, cost_tracker)

        # Score novelty (Call 4 — algorithmic + conditional Haiku)
        from novelty.novelty_scorer import (
            compute_algorithmic_novelty, score_novelty as score_novelty_fn,
            update_topic_suggestions,
        )
        from profile.vector_store import feature_hash_embed
        novelty_result = None
        if worth_analyzing:
            try:
                alg_novelty = compute_algorithmic_novelty(
                    summary.get("tags", []),
                    summary.get("summary", ""),
                    db,
                    embed_fn=feature_hash_embed,
                )
                novelty_result = score_novelty_fn(
                    summary, alg_novelty,
                    profile_manager=pm,
                    db=db,
                    cost_tracker=cost_tracker,
                )
            except Exception:
                novelty_result = None

        # Generate filename for DB reference
        title = summary["title"] or "Untitled"
        slug = slugify(title)
        date = datetime.now().strftime("%Y-%m-%d")
        filename = f"{date}_{slug}.md"

        # Compute per-item cost
        item_cost = sum(e["cost"] for e in cost_tracker.items[pre_cost_count:])
        item_input_tokens = sum(e["input_tokens"] for e in cost_tracker.items[pre_cost_count:])
        item_output_tokens = sum(e["output_tokens"] for e in cost_tracker.items[pre_cost_count:])

        # Save to DB
        row_id = db.save_item({
            "url": item.get("url"),
            "content_type": str(item.get("type", "")),
            "title": summary.get("title", ""),
            "summary": summary.get("summary", ""),
            "takeaways": summary.get("takeaways", []),
            "tags": summary.get("tags", []),
            "relevance_score": relevance.get("score", 0) if relevance else 0,
            "relevance_priority": relevance.get("priority", "") if relevance else "",
            "relevance_reason": relevance.get("reason", "") if relevance else "",
            "relevance_domains": relevance.get("domains", []) if relevance else [],
            "source_file": item.get("source", ""),
            "markdown_file": filename,
            "extracted_text": item.get("extracted_text", "")[:50000],
            "input_tokens": item_input_tokens,
            "output_tokens": item_output_tokens,
            "cost": item_cost,
            "project_connections": connections.get("project_connections", []) if connections else [],
            "trend_signal": connections.get("trend_signal", "") if connections else "",
            "dossier_file": "",
            "novelty_score": novelty_result.get("score", 0) if novelty_result else 0,
            "new_topics": novelty_result.get("new_topics", []) if novelty_result else [],
            "novelty_reason": novelty_result.get("reason", "") if novelty_result else "",
        })

        # Update topic suggestions
        if novelty_result and novelty_result.get("new_topics"):
            update_topic_suggestions(novelty_result["new_topics"], row_id, db)

        return ProcessResponse(
            id=row_id,
            title=summary.get("title", ""),
            relevance_score=relevance.get("score", 0) if relevance else 0,
            relevance_priority=relevance.get("priority", "") if relevance else "",
            markdown_file=filename,
            cost=item_cost,
            novelty_score=novelty_result.get("score", 0) if novelty_result else 0,
            new_topics=novelty_result.get("new_topics", []) if novelty_result else [],
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api.app:app", host="127.0.0.1", port=8000, reload=True)
