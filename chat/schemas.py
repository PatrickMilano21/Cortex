"""Pydantic models for chat system — Layer 1-4 schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Layer 1: Short-term memory (conversation + messages)
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    id: int = 0
    conversation_id: int = 0
    role: Literal["user", "assistant"]
    content: str
    sources_used: list[dict] = Field(default_factory=list)
    model_used: str = ""
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: str = ""


class Conversation(BaseModel):
    id: int = 0
    title: str = ""
    model: str = "haiku"
    metadata: dict = Field(default_factory=dict)
    summary: ConversationSummary | None = None
    message_count: int = 0
    created_at: str = ""
    updated_at: str = ""


# ---------------------------------------------------------------------------
# Layer 2: Episodic memory
# ---------------------------------------------------------------------------

class ConversationSummary(BaseModel):
    topics_discussed: list[str] = Field(default_factory=list)
    key_outcomes: list[str] = Field(default_factory=list)
    follow_up_needed: list[str] = Field(default_factory=list)
    summary_text: str = Field(default="", max_length=500)


class EpisodicEvent(BaseModel):
    id: int = 0
    type: str  # preference, insight, workflow, correction, question_pattern
    topic: str
    domain: str = ""
    outcome: str = ""
    context: str = ""
    confidence: float = 1.0
    source_type: str = ""  # conversation, manual
    source_id: int = 0
    superseded_by: int | None = None
    created_at: str = ""


# ---------------------------------------------------------------------------
# Layer 3: Semantic memory (retriever output)
# ---------------------------------------------------------------------------

class ChatSource(BaseModel):
    index: int  # 1-based for citation
    type: str  # "digest", "profile", "conversation"
    id: int | str = 0  # item id for digest, chunk id for profile
    title: str = ""
    snippet: str = ""
    score: float | int = 0


# ---------------------------------------------------------------------------
# Layer 4: Procedural memory (system config)
# ---------------------------------------------------------------------------

class AnswerPolicies(BaseModel):
    detail_level: str = "technical"
    citation_style: str = "numbered_inline"
    model_knowledge: str = "Actively contribute your own analysis. Don't limit to retrieved sources."
    source_distinction: str = "Cite [1][2] for retrieved content. Label your own contributions as 'From my analysis.'"
    thinking_partner: str = "Challenge, extend, connect, suggest — don't just retrieve."
    admit_uncertainty: bool = True


class DomainRules(BaseModel):
    trading: str = "No trade recommendations. Focus on frameworks and thesis evaluation."
    engineering: str = "Include code examples. Reference active projects."
    career: str = "Positioning and differentiation, not generic tips."


class SafetyConstraints(BaseModel):
    no_fabrication: str = "Never fabricate digest items or profile content that doesn't exist."
    source_labeling: str = "Clearly distinguish between retrieved facts (cited) and model analysis (labeled)."
    no_self_modification: str = "Never modify procedural rules based on chat conversation."
    both_valuable: str = "Both retrieved facts AND model knowledge are valuable — just label them differently."


class ExplorationPolicy(BaseModel):
    bring_own_research: str = "Contribute insights beyond retrieved context."
    cross_domain: str = "Surface links Patrick might not see."
    growth_oriented: str = "New topics = potential growth, not noise."
    stale_event_decay_days: int = 60
    challenge_assumptions: str = "Don't just confirm what's already known."


class RetrievalConfig(BaseModel):
    n_digest: int = 5
    n_profile: int = 5
    n_conversations: int = 3
    n_episodic: int = 3
    conversation_window: int = 20


class ProceduralConfig(BaseModel):
    schema_version: int = 1
    answer_policies: AnswerPolicies = Field(default_factory=AnswerPolicies)
    domain_rules: DomainRules = Field(default_factory=DomainRules)
    safety_constraints: SafetyConstraints = Field(default_factory=SafetyConstraints)
    exploration_policy: ExplorationPolicy = Field(default_factory=ExplorationPolicy)
    retrieval_config: RetrievalConfig = Field(default_factory=RetrievalConfig)
