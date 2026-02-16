"""Agent 2 Executor — write approved suggestions to staging folder."""

from datetime import datetime
from pathlib import Path

from data.database import DigestDatabase


STAGING_ROOT = Path.home() / "Desktop" / "Agent2_Staging"


def execute_suggestion(suggestion: dict, db: DigestDatabase) -> dict:
    """Write an approved suggestion to the staging folder.

    Creates or appends to the target file, then marks the suggestion
    as 'executed' in the database.

    Returns dict with status and path info.
    """
    target_path = suggestion.get("target_path", "")
    proposed_content = suggestion.get("proposed_content", "")

    if not target_path or not proposed_content:
        db.update_suggestion_status(suggestion["id"], "failed")
        return {"status": "failed", "error": "Missing target_path or proposed_content"}

    target = (STAGING_ROOT / target_path).resolve()
    # Guard: resolved path must stay within STAGING_ROOT
    if not str(target).startswith(str(STAGING_ROOT.resolve())):
        db.update_suggestion_status(suggestion["id"], "failed")
        return {"status": "failed", "error": "Invalid target_path — escapes staging folder"}

    target.parent.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    source_title = suggestion.get("source_title", suggestion.get("title", "Unknown"))

    # Build metadata header
    user_instructions = suggestion.get("user_instructions", "")
    evidence = suggestion.get("evidence", "")
    meta_lines = [f"- **Source**: {source_title}"]
    if user_instructions:
        meta_lines.append(f"- **Prompt**: {user_instructions}")
    if evidence:
        meta_lines.append(f"- **Evidence**: {evidence}")
    meta_block = "\n".join(meta_lines)

    try:
        if target.exists():
            # Append to existing file
            with open(target, "a", encoding="utf-8") as f:
                f.write(f"\n\n---\n_Added {today}_\n\n{meta_block}\n\n")
                f.write(proposed_content)
            action = "appended"
        else:
            # Create new file
            with open(target, "w", encoding="utf-8") as f:
                f.write(f"# {suggestion.get('title', 'Untitled')}\n\n")
                f.write(f"_Created {today}_\n\n{meta_block}\n\n")
                f.write(proposed_content)
            action = "created"

        # Mark as executed in DB
        db.update_suggestion_status(suggestion["id"], "executed")

        return {
            "status": "executed",
            "staging_path": str(target),
            "action": action,
            "size": len(proposed_content),
        }

    except Exception as e:
        db.update_suggestion_status(suggestion["id"], "failed")
        return {"status": "failed", "error": str(e)}
