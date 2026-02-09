import time
import anthropic
from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, MAX_CONTENT_CHARS, MAX_OUTPUT_TOKENS, PER_ITEM_MAX_USD
from summarize.cost_tracker import CostTracker, estimate_cost

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SUMMARIZE_PROMPT = """You are an AI research analyst. Analyze the following content and provide:

1. **Title**: A clear, concise title for this content (if not obvious from the text)
2. **Summary**: A concise summary (2-3 paragraphs) capturing the main points
3. **Key Takeaways**: A bulleted list of the most important insights
4. **Tags**: Relevant category tags (e.g., #AI, #LLM, #MachineLearning, #Research, #ProductLaunch)

Format your response exactly like this:

## Title
[title here]

## Summary
[summary here]

## Key Takeaways
- [takeaway 1]
- [takeaway 2]
- [takeaway 3]

## Tags
[#tag1 #tag2 #tag3]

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
        print(f"  SKIPPED: estimated cost ${est_cost:.4f} exceeds per-item cap ${PER_ITEM_MAX_USD:.2f}")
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
        print(f"  SKIPPED: would exceed session budget (${remaining:.4f} remaining)")
        return {
            "title": "Skipped (Budget Limit)",
            "summary": f"Session budget of ${cost_tracker.budget:.2f} would be exceeded. "
                        f"${remaining:.4f} remaining. Increase SESSION_BUDGET_USD in .env to process more.",
            "takeaways": [],
            "tags": [],
            "raw_response": "",
            "skipped": True,
        }

    prompt = SUMMARIZE_PROMPT.format(content=truncated)

    for attempt in range(3):
        try:
            response = client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=MAX_OUTPUT_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text

            # Track actual token usage
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            if cost_tracker:
                item_cost = cost_tracker.record(
                    input_tokens, output_tokens,
                    item_label=source_url[:50] or content_type,
                )
                print(f"  Tokens: {input_tokens:,} in / {output_tokens:,} out | Cost: ${item_cost:.4f}")

            result = _parse_response(raw)
            result["skipped"] = False
            return result

        except anthropic.RateLimitError:
            wait = 2 ** (attempt + 1)
            print(f"  Rate limited, waiting {wait}s...")
            time.sleep(wait)
        except Exception as e:
            print(f"  Summarization error: {e}")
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

    return {"title": "", "summary": "", "takeaways": [], "tags": [], "raw_response": "", "skipped": False}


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
            result["tags"] = [t.strip() for t in tag_text.split() if t.startswith("#")]

    return result
