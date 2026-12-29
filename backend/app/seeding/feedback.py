"""Synthetic customer feedback generation matching conversation ownership."""

from datetime import timedelta
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid


def generate_feedback(
    config: SeedConfig,
    conv_topics: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Generate synthetic ratings (-1 or 1) on AI messages owned by conversation owner."""
    feedback_rows: list[dict[str, Any]] = []
    used_msg_ids: set[Any] = set()

    for entry in conv_topics:
        if len(feedback_rows) >= config.counts.feedback:
            break
        conv = entry["conv"]
        for msg_id in entry["ai_msg_ids"]:
            if len(feedback_rows) >= config.counts.feedback:
                break
            if msg_id in used_msg_ids:
                continue
            used_msg_ids.add(msg_id)
            idx = len(feedback_rows) + 1
            rating = 1 if idx % 5 != 0 else -1
            comment = (
                "Clear and accurate answer."
                if rating == 1
                else "Needed faster escalation to human agent."
            )
            feedback_rows.append(
                {
                    "id": deterministic_uuid(config.seed, config.profile, "feedback", idx),
                    "message_id": msg_id,
                    "user_id": conv["user_id"],
                    "rating": rating,
                    "comment": comment,
                    "created_at": conv["last_message_at"] + timedelta(minutes=5),
                }
            )

    return feedback_rows
