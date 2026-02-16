import logging
import time
import anthropic
from chat._client import get_client as _get_client

logger = logging.getLogger(__name__)
from config import CLAUDE_MODEL, MAX_CONTENT_CHARS, MAX_OUTPUT_TOKENS, PER_ITEM_MAX_USD
from summarize.cost_tracker import CostTracker, estimate_cost

SUMMARIZE_PROMPT = """You are an intelligence analyst. Extract what is new, notable, and specific from this content. Not a generic summary — an intelligence brief.

Content type: {content_type}

Respond in exactly this format:

## Title
A specific, descriptive title. Use names, numbers, or claims when available.
Bad: "AI Developments in 2026". Good: "Anthropic Launches Claude 4.5 with 200K Context Window"

## Summary
1-2 focused paragraphs on what is NEW or NOTABLE. Lead with the most important finding.
- Preserve specific numbers, dates, percentages, and named entities exactly as stated
- Do NOT paraphrase data into vague language ("$2.3B revenue, up 40% YoY" not "strong financial performance")
- If the content makes a specific claim or argument, state it directly
- For tweets: focus on the core claim or opinion being stated
- For videos: cut through filler — extract only substantive points

## Key Takeaways
3-5 bullets. Each must be:
- Specific: includes a name, number, date, or concrete detail
- Non-obvious: something the reader wouldn't already know
- Self-contained: makes sense without reading the full summary
Bad: "AI is advancing rapidly." Good: "Claude 4.5 scores 92% on GPQA, up from 84% on 3.5."
Bad: "This could have significant implications." Good: "Apple's on-device LLM runs at 30 tokens/sec on M4, enabling offline chat."

## Tags
3-6 tags. Rules:
- Lowercase with # prefix: #ai, #volatility, #python
- Specific over generic: #options-trading not #finance, #rag not #ai-tools
- Hyphens for multi-word: #machine-learning, #agent-orchestration
- Use standard forms: #ai (not #artificial-intelligence), #ml (not #machine-learning), #llm (not #large-language-models), #vol (not #vix-trading)

Content to analyze:
{content}
"""


def summarize_content(
    text: str,
    source_url: str = "",
    content_type: str = "",
    cost_tracker: CostTracker | None = None,
) -> dict:
    """
    Send content to Claude for summarization.

    Returns dict with keys: title, summary, takeaways, tags, raw_response, skipped
    """
    if not text or text.startswith("[Could not extract"):
        return {
            "title": "Extraction Failed",
            "summary": text,
            "takeaways": [],
            "tags": [],
            "raw_response": "",
            "skipped": False,
        }

    # Truncate to configured max
    truncated = text[:MAX_CONTENT_CHARS]

    # Check per-item cost cap
    est_cost = estimate_cost(truncated)
    if est_cost > PER_ITEM_MAX_USD:
        logger.info("SKIPPED: estimated cost $%.4f exceeds per-item cap $%.2f", est_cost, PER_ITEM_MAX_USD)
        return {
            "title": "Skipped (Cost Cap)",
            "summary": f"Estimated cost ${est_cost:.4f} exceeded per-item limit of ${PER_ITEM_MAX_USD:.2f}. "
                        f"Content was {len(text):,} chars. Increase PER_ITEM_MAX_USD in .env to process.",
            "takeaways": [],
            "tags": [],
            "raw_response": "",
            "skipped": True,
        }

    # Check session budget
    if cost_tracker and cost_tracker.would_exceed_budget(len(truncated) // 4):
        remaining = cost_tracker.budget_remaining()
        logger.info("SKIPPED: would exceed session budget ($%.4f remaining)", remaining)
        return {
            "title": "Skipped (Budget Limit)",
            "summary": f"Session budget of ${cost_tracker.budget:.2f} would be exceeded. "
                        f"${remaining:.4f} remaining. Increase SESSION_BUDGET_USD in .env to process more.",
            "takeaways": [],
            "tags": [],
            "raw_response": "",
            "skipped": True,
        }

    # Map content_type to readable label
    type_labels = {
        "text": "raw text",
        "link": "article/webpage",
        "video": "video transcript",
        "tweet": "tweet or thread",
    }
    prompt = SUMMARIZE_PROMPT.format(
        content=truncated,
        content_type=type_labels.get(content_type, "article/webpage"),
    )

    for attempt in range(3):
        try:
            response = _get_client().messages.create(
                model=CLAUDE_MODEL,
                max_tokens=MAX_OUTPUT_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
            if not response.content:
                raise ValueError("API returned empty content")
            raw = response.content[0].text

            # Track actual token usage
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            if cost_tracker:
                item_cost = cost_tracker.record(
                    input_tokens, output_tokens,
                    item_label=source_url[:50] or content_type,
                )
                logger.info("Tokens: %s in / %s out | Cost: $%.4f", f"{input_tokens:,}", f"{output_tokens:,}", item_cost)

            result = _parse_response(raw)
            result["skipped"] = False
            return result

        except anthropic.RateLimitError:
            wait = 2 ** (attempt + 1)
            logger.warning("Rate limited, waiting %ds...", wait)
            time.sleep(wait)
        except Exception as e:
            logger.error("Summarization error: %s", e)
            if attempt == 2:
                return {
                    "title": "Summarization Failed",
                    "summary": f"Error: {e}",
                    "takeaways": [],
                    "tags": [],
                    "raw_response": "",
                    "skipped": False,
                }
            time.sleep(1)

    # All retries exhausted (rate-limited or other transient failures)
    return {
        "title": "Summarization Failed",
        "summary": "Error: rate limit exceeded after 3 retries",
        "takeaways": [],
        "tags": [],
        "raw_response": "",
        "skipped": True,
    }


def _parse_response(raw: str) -> dict:
    """Parse the structured Claude response into components."""
    result = {
        "title": "",
        "summary": "",
        "takeaways": [],
        "tags": [],
        "raw_response": raw,
    }

    sections = raw.split("## ")
    for section in sections:
        if section.startswith("Title"):
            result["title"] = section.replace("Title", "", 1).strip()
        elif section.startswith("Summary"):
            result["summary"] = section.replace("Summary", "", 1).strip()
        elif section.startswith("Key Takeaways"):
            lines = section.replace("Key Takeaways", "", 1).strip().split("\n")
            result["takeaways"] = [
                line.strip().lstrip("- ").strip()
                for line in lines
                if line.strip().startswith("-")
            ]
        elif section.startswith("Tags"):
            tag_text = section.replace("Tags", "", 1).strip()
            raw_tags = [t.strip() for t in tag_text.split() if t.startswith("#")]
            result["tags"] = _normalize_tags(raw_tags)

    return result


# Tag alias map — merge common variations into canonical forms
_TAG_ALIASES = {
    "#artificial-intelligence": "#ai",
    "#artificialintelligence": "#ai",
    "#machine-learning": "#ml",
    "#machinelearning": "#ml",
    "#large-language-models": "#llm",
    "#large-language-model": "#llm",
    "#largelanguagemodel": "#llm",
    "#largelanguagemodels": "#llm",
    "#deep-learning": "#dl",
    "#deeplearning": "#dl",
    "#natural-language-processing": "#nlp",
    "#vix-trading": "#vol",
    "#volatility-trading": "#vol",
    "#options": "#options-trading",
    "#javascript": "#js",
    "#typescript": "#ts",
    "#react.js": "#react",
    "#reactjs": "#react",
    "#next.js": "#nextjs",
    "#node.js": "#nodejs",
}


def _normalize_tags(tags: list[str]) -> list[str]:
    """Normalize tags: lowercase, merge aliases, deduplicate."""
    seen = set()
    normalized = []
    for tag in tags:
        t = tag.lower().strip()
        t = _TAG_ALIASES.get(t, t)
        if t not in seen:
            seen.add(t)
            normalized.append(t)
    return normalized
