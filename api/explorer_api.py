"""FastAPI router for Explorer endpoints.

Generates interactive flow diagrams from questions via Haiku + RAG.

Mounted at /api/explorer/ in the main app.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from config import SESSION_BUDGET_USD
from summarize.cost_tracker import CostTracker


router = APIRouter(prefix="/api/explorer", tags=["explorer"])


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class RefineRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)


class Refinement(BaseModel):
    question: str
    scope: str = ""


class RefineResponse(BaseModel):
    refinements: list[Refinement]
    cost_usd: float = 0.0


class GenerateRequest(BaseModel):
    question: str = Field(..., min_length=5, max_length=1000)


class GenerateResponse(BaseModel):
    title: str
    description: str
    nodes: list[dict]
    edges: list[dict]
    sources_used: list[dict] = []
    model_used: str = ""
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/refine", response_model=RefineResponse)
async def refine(request: Request, body: RefineRequest):
    """Refine a rough question into 3 specific alternatives."""
    from explorer.engine import refine_question

    db = request.app.state.db
    pm = request.app.state.profile_manager

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)

    refinements = await asyncio.to_thread(
        refine_question,
        body.question,
        db,
        profile_manager=pm,
        cost_tracker=cost_tracker,
    )

    if refinements is None:
        raise HTTPException(
            status_code=422,
            detail="Could not refine question. Try a different question.",
        )

    return RefineResponse(
        refinements=[Refinement(**r) for r in refinements],
        cost_usd=round(cost_tracker.total_cost, 6),
    )


@router.post("/generate", response_model=GenerateResponse)
async def generate(request: Request, body: GenerateRequest):
    """Generate an interactive flow diagram from a question."""
    from explorer.engine import generate_diagram

    db = request.app.state.db
    pm = request.app.state.profile_manager

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)

    result = await asyncio.to_thread(
        generate_diagram,
        body.question,
        db,
        profile_manager=pm,
        cost_tracker=cost_tracker,
    )

    if result is None:
        raise HTTPException(
            status_code=422,
            detail="Could not generate diagram. Try rephrasing your question.",
        )

    diagram = result["diagram"]
    return GenerateResponse(
        title=diagram["title"],
        description=diagram["description"],
        nodes=diagram["nodes"],
        edges=diagram["edges"],
        sources_used=result.get("sources_used", []),
        model_used=result.get("model_used", ""),
        cost_usd=result.get("cost_usd", 0.0),
        input_tokens=result.get("input_tokens", 0),
        output_tokens=result.get("output_tokens", 0),
    )
