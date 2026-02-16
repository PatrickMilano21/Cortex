"""FastAPI router for Agent 2 endpoints.

Provides user-directed suggest, suggestion management (list/get/approve/execute/reject/edit),
scan, execution history, and preference profile endpoints.

Mounted at /api/agent/ in the main app.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker
from config import SESSION_BUDGET_USD


router = APIRouter(prefix="/api/agent", tags=["agent"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class SuggestionItem(BaseModel):
    id: int
    digest_item_id: int
    suggestion_type: str
    domain: str
    title: str
    description: str
    proposed_content: str = ""
    target_path: str = ""
    evidence: str = ""
    confidence: str = "medium"
    status: str = "pending"
    user_reason: str | None = None
    user_instructions: str = ""
    created_at: str | None = None
    decided_at: str | None = None
    executed_at: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    source_title: str = ""


class SuggestionListResponse(BaseModel):
    count: int
    suggestions: list[SuggestionItem]


class ScanResponse(BaseModel):
    items_scanned: int
    suggestions_generated: int
    items_skipped: int
    cost_usd: float
    suggestions: list[SuggestionItem]


class SuggestRequest(BaseModel):
    item_id: int
    instructions: str | None = None


class SuggestResponse(BaseModel):
    status: str
    suggestion: SuggestionItem | None = None
    skip_reason: str | None = None
    existing: bool = False


class ApproveRequest(BaseModel):
    reason: str | None = None


class RejectRequest(BaseModel):
    reason: str | None = None


class EditRequest(BaseModel):
    proposed_content: str


class ApproveResponse(BaseModel):
    status: str
    id: int


class ExecuteResponse(BaseModel):
    status: str
    staging_path: str = ""
    action: str = ""


class RejectResponse(BaseModel):
    status: str
    id: int


class EditResponse(BaseModel):
    status: str
    id: int


class HistoryResponse(BaseModel):
    count: int
    outcomes: list[dict]


class ProfileResponse(BaseModel):
    acceptance_stats: dict = {}
    domain_stats: dict = {}
    patterns: dict = {}
    total_outcomes: int = 0


class InsightsResponse(BaseModel):
    insights: list[dict] = []
    outcome_count_at_generation: int = 0
    patterns_hash: str = ""
    generation_cost_usd: float = 0.0
    generated_at: str | None = None


class RefreshInsightsResponse(BaseModel):
    status: str
    insight_count: int = 0
    cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _db(request: Request) -> DigestDatabase:
    return request.app.state.db


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/suggest", response_model=SuggestResponse)
def suggest(request: Request, body: SuggestRequest):
    """Generate a suggestion for a specific item (user-directed flow).

    Idempotency gate: if the item already has a pending suggestion,
    returns it instead of generating a new one.
    """
    from agent.suggester import generate_suggestion

    db = _db(request)
    pm = request.app.state.profile_manager

    # Check item exists
    item = db.get_by_id(body.item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    # Idempotency gate: return existing pending suggestion
    existing = db.get_pending_suggestion_for_item(body.item_id)
    if existing:
        return SuggestResponse(
            status="existing",
            suggestion=SuggestionItem(**existing),
            existing=True,
        )

    # Generate suggestion via Haiku
    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    suggestion = generate_suggestion(
        item, db,
        profile_manager=pm,
        cost_tracker=cost_tracker,
        user_instructions=body.instructions,
    )

    if suggestion is None:
        return SuggestResponse(
            status="skipped",
            skip_reason="Haiku determined no action warranted for this item.",
        )

    # Store user_instructions in the suggestion record
    suggestion["user_instructions"] = body.instructions or ""

    # Save to DB
    row_id = db.save_suggestion(suggestion)
    full = db.get_suggestion(row_id)

    return SuggestResponse(
        status="created",
        suggestion=SuggestionItem(**full) if full else None,
    )


@router.post("/scan", response_model=ScanResponse)
def scan(request: Request):
    """Scan for unprocessed high-score items and generate suggestions."""
    from agent.scanner import scan_for_new_items
    from agent.suggester import generate_suggestions_batch

    db = _db(request)
    pm = request.app.state.profile_manager

    # Find unprocessed items
    items = scan_for_new_items(db)
    if not items:
        return ScanResponse(
            items_scanned=0, suggestions_generated=0,
            items_skipped=0, cost_usd=0.0, suggestions=[],
        )

    # Generate suggestions with cost tracking
    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    saved = generate_suggestions_batch(
        items, db, profile_manager=pm, cost_tracker=cost_tracker,
    )

    # Build response with enriched suggestions
    suggestion_items = []
    for s in saved:
        # Fetch the full saved row to get all fields
        full = db.get_suggestion(s["id"])
        if full:
            suggestion_items.append(SuggestionItem(**full))

    total_cost = sum(s.get("cost_usd", 0) for s in saved)

    return ScanResponse(
        items_scanned=len(items),
        suggestions_generated=len(saved),
        items_skipped=len(items) - len(saved),
        cost_usd=round(total_cost, 6),
        suggestions=suggestion_items,
    )


@router.get("/suggestions", response_model=SuggestionListResponse)
def list_suggestions(
    request: Request,
    status: str | None = Query(None),
    domain: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """List agent suggestions with optional filters."""
    db = _db(request)
    rows = db.list_suggestions(status=status, domain=domain, limit=limit)
    items = [SuggestionItem(**r) for r in rows]
    return SuggestionListResponse(count=len(items), suggestions=items)


@router.get("/suggestions/{suggestion_id}", response_model=SuggestionItem)
def get_suggestion(request: Request, suggestion_id: int):
    """Get a single suggestion by ID."""
    db = _db(request)
    row = db.get_suggestion(suggestion_id)
    if not row:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    return SuggestionItem(**row)


@router.post("/suggestions/{suggestion_id}/approve", response_model=ApproveResponse)
def approve_suggestion(request: Request, suggestion_id: int, body: ApproveRequest = ApproveRequest()):
    """Approve a suggestion (marks status only — does NOT execute).

    Use POST /suggestions/{id}/execute to write files after approving.
    """
    from agent.memory import record_outcome

    db = _db(request)
    suggestion = db.get_suggestion(suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion["status"] != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Suggestion already {suggestion['status']}",
        )

    db.update_suggestion_status(suggestion_id, "approved", user_reason=body.reason)

    # Record outcome for memory/learning
    record_outcome(suggestion, "approved", body.reason, db)

    return ApproveResponse(status="approved", id=suggestion_id)


@router.post("/suggestions/{suggestion_id}/execute", response_model=ExecuteResponse)
def execute_approved_suggestion(request: Request, suggestion_id: int):
    """Execute an approved suggestion (write to staging folder).

    Only works on suggestions with status 'approved'. Returns 409 otherwise.
    """
    from agent.executor import execute_suggestion

    db = _db(request)
    suggestion = db.get_suggestion(suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion["status"] != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot execute — suggestion is '{suggestion['status']}' (must be 'approved')",
        )

    result = execute_suggestion(suggestion, db)

    if result["status"] == "failed":
        raise HTTPException(status_code=500, detail=result.get("error", "Execution failed"))

    return ExecuteResponse(
        status="executed",
        staging_path=result.get("staging_path", ""),
        action=f"{result.get('action', 'wrote')} {result.get('size', 0)} chars",
    )


@router.post("/suggestions/{suggestion_id}/reject", response_model=RejectResponse)
def reject_suggestion(request: Request, suggestion_id: int, body: RejectRequest = RejectRequest()):
    """Reject a suggestion with optional reason.

    Allows rejecting both 'pending' and 'approved' suggestions
    (user can change mind before executing).
    """
    from agent.memory import record_outcome

    db = _db(request)
    suggestion = db.get_suggestion(suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion["status"] not in ("pending", "approved"):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot reject — suggestion is '{suggestion['status']}'",
        )

    db.update_suggestion_status(suggestion_id, "rejected", user_reason=body.reason)

    # Record outcome for memory/learning
    record_outcome(suggestion, "rejected", body.reason, db)

    return RejectResponse(status="rejected", id=suggestion_id)


@router.post("/suggestions/{suggestion_id}/edit", response_model=EditResponse)
def edit_suggestion(request: Request, suggestion_id: int, body: EditRequest):
    """Edit a suggestion's proposed content (keeps it pending)."""
    db = _db(request)
    suggestion = db.get_suggestion(suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion["status"] != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot edit — suggestion already {suggestion['status']}",
        )

    db.update_suggestion_status(
        suggestion_id, "pending", edited_content=body.proposed_content,
    )

    return EditResponse(status="edited", id=suggestion_id)


@router.get("/history", response_model=HistoryResponse)
def history(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
):
    """Get execution history (all outcomes)."""
    db = _db(request)
    outcomes = db.list_outcomes(limit=limit)
    return HistoryResponse(count=len(outcomes), outcomes=outcomes)


@router.get("/profile", response_model=ProfileResponse)
def preference_profile(request: Request):
    """Get the agent's learned preference profile."""
    db = _db(request)
    profile = db.get_preference_profile()
    if not profile:
        return ProfileResponse()
    return ProfileResponse(
        acceptance_stats=profile.get("acceptance_stats", {}),
        domain_stats=profile.get("domain_stats", {}),
        patterns=profile.get("patterns", {}),
        total_outcomes=profile.get("total_outcomes", 0),
    )


@router.get("/insights", response_model=InsightsResponse)
def get_insights(request: Request):
    """Get current curated insights (Layer 3).

    Returns empty response if no insights have been generated yet.
    """
    db = _db(request)
    curated = db.get_curated_insights()
    if not curated:
        return InsightsResponse()
    return InsightsResponse(
        insights=curated.get("insights", []),
        outcome_count_at_generation=curated.get("outcome_count_at_generation", 0),
        patterns_hash=curated.get("patterns_hash", ""),
        generation_cost_usd=curated.get("generation_cost_usd", 0.0),
        generated_at=curated.get("generated_at"),
    )


@router.post("/insights/refresh", response_model=RefreshInsightsResponse)
def refresh_insights(request: Request):
    """Force-regenerate curated insights (bypasses threshold checks).

    Returns 'skipped' if no Layer 2 profile exists (need outcomes first).
    """
    from agent.memory import generate_curated_insights

    db = _db(request)

    # Need at least a preference profile
    profile = db.get_preference_profile()
    if not profile:
        return RefreshInsightsResponse(status="skipped")

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    insights = generate_curated_insights(db, cost_tracker=cost_tracker)

    if insights is None:
        return RefreshInsightsResponse(status="failed")

    return RefreshInsightsResponse(
        status="generated",
        insight_count=len(insights),
        cost_usd=round(cost_tracker.total_cost, 6),
    )
