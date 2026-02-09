import json
from datetime import datetime
from pathlib import Path
from config import COST_PER_M_INPUT_TOKENS, COST_PER_M_OUTPUT_TOKENS, SESSION_BUDGET_USD, PROJECT_DIR

COST_LOG_PATH = PROJECT_DIR / "cost_log.json"


class CostTracker:
    """Tracks API token usage and costs across a session."""

    def __init__(self, budget: float = SESSION_BUDGET_USD):
        self.budget = budget
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cost = 0.0
        self.items: list[dict] = []

    def record(
        self,
        input_tokens: int,
        output_tokens: int,
        item_label: str = "",
        input_price: float | None = None,
        output_price: float | None = None,
    ):
        """Record token usage from a single API call.

        Optional input_price/output_price override the default Sonnet pricing
        (e.g. pass Haiku pricing for relevance scoring calls).
        """
        ip = input_price if input_price is not None else COST_PER_M_INPUT_TOKENS
        op = output_price if output_price is not None else COST_PER_M_OUTPUT_TOKENS
        input_cost = (input_tokens / 1_000_000) * ip
        output_cost = (output_tokens / 1_000_000) * op
        item_cost = input_cost + output_cost

        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cost += item_cost

        self.items.append({
            "label": item_label,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost": item_cost,
        })

        return item_cost

    def would_exceed_budget(self, estimated_input_tokens: int) -> bool:
        """Check if processing another item would likely exceed the budget."""
        estimated_cost = (estimated_input_tokens / 1_000_000) * COST_PER_M_INPUT_TOKENS
        # Add a rough estimate for output tokens (~2000 tokens typical)
        estimated_cost += (2000 / 1_000_000) * COST_PER_M_OUTPUT_TOKENS
        return (self.total_cost + estimated_cost) > self.budget

    def budget_remaining(self) -> float:
        return max(0.0, self.budget - self.total_cost)

    def save_to_log(self):
        """Append this run's cost data to the persistent cost log."""
        run_entry = {
            "timestamp": datetime.now().isoformat(),
            "total_cost": round(self.total_cost, 6),
            "budget": self.budget,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "items_processed": len(self.items),
            "items": [
                {
                    "label": item["label"],
                    "input_tokens": item["input_tokens"],
                    "output_tokens": item["output_tokens"],
                    "cost": round(item["cost"], 6),
                }
                for item in self.items
            ],
        }

        # Load existing log or start fresh
        if COST_LOG_PATH.exists():
            try:
                log = json.loads(COST_LOG_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, ValueError):
                log = {"runs": [], "lifetime_cost": 0.0}
        else:
            log = {"runs": [], "lifetime_cost": 0.0}

        log["runs"].append(run_entry)
        log["lifetime_cost"] = round(
            sum(r["total_cost"] for r in log["runs"]), 6
        )

        COST_LOG_PATH.write_text(
            json.dumps(log, indent=2), encoding="utf-8"
        )

        return log["lifetime_cost"]

    def print_summary(self):
        """Print a cost summary for the session and save to log."""
        # Save first so we have lifetime cost
        lifetime_cost = self.save_to_log()

        print(f"\n{'=' * 60}")
        print(f"  COST SUMMARY")
        print(f"{'=' * 60}")
        print(f"  Budget:          ${self.budget:.2f}")
        print(f"  This run:        ${self.total_cost:.4f}")
        print(f"  Remaining:       ${self.budget_remaining():.4f}")
        print(f"  Input tokens:    {self.total_input_tokens:,}")
        print(f"  Output tokens:   {self.total_output_tokens:,}")
        print(f"{'-' * 60}")
        for item in self.items:
            print(f"  {item['label'][:45]:<45} ${item['cost']:.4f}")
        print(f"{'-' * 60}")
        print(f"  LIFETIME TOTAL:  ${lifetime_cost:.4f}")
        print(f"  (logged to cost_log.json)")
        print(f"{'=' * 60}")


def estimate_tokens(text: str) -> int:
    """Rough estimate: ~4 characters per token for English text."""
    return len(text) // 4


def estimate_cost(text: str) -> float:
    """Estimate the cost of summarizing a piece of text."""
    input_tokens = estimate_tokens(text)
    input_cost = (input_tokens / 1_000_000) * COST_PER_M_INPUT_TOKENS
    output_cost = (2000 / 1_000_000) * COST_PER_M_OUTPUT_TOKENS  # assume max output
    return input_cost + output_cost
