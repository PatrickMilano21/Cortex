"""Tests for summarize/cost_tracker.py - cost tracking and budget guardrails."""
import json
from summarize.cost_tracker import CostTracker, estimate_tokens, estimate_cost


class TestEstimateTokens:

    def test_short_text(self):
        assert estimate_tokens("hello world") == 2  # 11 chars // 4

    def test_empty_text(self):
        assert estimate_tokens("") == 0

    def test_longer_text(self):
        text = "x" * 4000
        assert estimate_tokens(text) == 1000


class TestEstimateCost:

    def test_short_content_cost(self):
        cost = estimate_cost("x" * 2000)
        # Input: 500 tokens * $3/M = $0.0015
        # Output: 2000 tokens * $15/M = $0.03
        # Total: ~$0.0315
        assert 0.03 < cost < 0.04

    def test_empty_content(self):
        cost = estimate_cost("")
        # Just output cost estimate
        assert cost > 0  # Still has output estimate


class TestCostTracker:

    def test_record_single_item(self):
        tracker = CostTracker(budget=1.00)
        item_cost = tracker.record(1000, 500, "test-item")

        assert tracker.total_input_tokens == 1000
        assert tracker.total_output_tokens == 500
        assert tracker.total_cost == item_cost
        assert len(tracker.items) == 1
        assert tracker.items[0]["label"] == "test-item"

    def test_record_multiple_items(self):
        tracker = CostTracker(budget=1.00)
        tracker.record(1000, 500, "item-1")
        tracker.record(2000, 800, "item-2")

        assert tracker.total_input_tokens == 3000
        assert tracker.total_output_tokens == 1300
        assert len(tracker.items) == 2

    def test_budget_remaining(self):
        tracker = CostTracker(budget=1.00)
        tracker.record(100_000, 50_000, "big-item")

        remaining = tracker.budget_remaining()
        assert remaining < 1.00
        assert remaining >= 0.0

    def test_would_exceed_budget_false(self):
        tracker = CostTracker(budget=10.00)
        assert tracker.would_exceed_budget(1000) is False

    def test_would_exceed_budget_true(self):
        tracker = CostTracker(budget=0.001)
        # With even small tokens, the output estimate ($0.03) will exceed $0.001
        assert tracker.would_exceed_budget(1000) is True

    def test_save_to_log(self, tmp_path, monkeypatch):
        # Redirect cost log to temp directory
        import summarize.cost_tracker as ct_module
        log_path = tmp_path / "cost_log.json"
        monkeypatch.setattr(ct_module, "COST_LOG_PATH", log_path)

        tracker = CostTracker(budget=1.00)
        tracker.record(1000, 500, "test-item")
        lifetime = tracker.save_to_log()

        assert log_path.exists()
        data = json.loads(log_path.read_text())
        assert len(data["runs"]) == 1
        assert data["runs"][0]["items_processed"] == 1
        assert data["lifetime_cost"] == lifetime

    def test_save_to_log_accumulates(self, tmp_path, monkeypatch):
        """Multiple saves should accumulate in the log."""
        import summarize.cost_tracker as ct_module
        log_path = tmp_path / "cost_log.json"
        monkeypatch.setattr(ct_module, "COST_LOG_PATH", log_path)

        # First run
        t1 = CostTracker(budget=1.00)
        t1.record(1000, 500, "run1-item")
        t1.save_to_log()

        # Second run
        t2 = CostTracker(budget=1.00)
        t2.record(2000, 800, "run2-item")
        lifetime = t2.save_to_log()

        data = json.loads(log_path.read_text())
        assert len(data["runs"]) == 2
        assert data["lifetime_cost"] > 0
        assert data["lifetime_cost"] == lifetime
