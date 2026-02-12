"""Chat evaluation — citation rate + groundedness checks.

Logs evaluation metrics for monitoring chat quality over time.
"""

from __future__ import annotations

import re


def evaluate_response(
    response: str,
    sources_used: list[dict],
) -> dict:
    """Evaluate a chat response for citation quality.

    Returns:
        dict with keys:
          - citation_count: number of [N] citations found in response
          - source_count: number of sources that were retrieved
          - citation_rate: citations / sources (0.0-1.0+)
          - has_model_label: whether response contains "From my analysis" or similar
          - uncited_claims: rough count of factual-sounding sentences without citations
    """
    # Count [N] citations in response
    citations = re.findall(r'\[(\d+)\]', response)
    unique_citations = set(int(c) for c in citations)
    citation_count = len(unique_citations)
    source_count = len(sources_used)

    # Citation rate
    citation_rate = citation_count / source_count if source_count > 0 else 0.0

    # Check for model knowledge labeling
    model_labels = [
        "from my analysis",
        "from my understanding",
        "based on my knowledge",
        "from my perspective",
        "in my analysis",
    ]
    has_model_label = any(label in response.lower() for label in model_labels)

    # Count uncited factual claims (rough heuristic)
    sentences = re.split(r'[.!?]+', response)
    factual_keywords = {"is", "are", "was", "shows", "indicates", "means", "suggests", "reports"}
    uncited_claims = 0
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence or len(sentence) < 20:
            continue
        has_citation = bool(re.search(r'\[\d+\]', sentence))
        has_label = any(label in sentence.lower() for label in model_labels)
        has_factual = any(kw in sentence.lower().split() for kw in factual_keywords)
        if has_factual and not has_citation and not has_label:
            uncited_claims += 1

    return {
        "citation_count": citation_count,
        "source_count": source_count,
        "citation_rate": round(citation_rate, 3),
        "has_model_label": has_model_label,
        "uncited_claims": uncited_claims,
    }
