"""Synthetic escalated support ticket and ticket_message generation."""

import random
from datetime import timedelta
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid

_ESCALATION_REASONS = (
    "damaged_product",
    "complaint",
    "refund_authorization",
    "wrong_item",
    "explicit_human_request",
)


def generate_tickets_and_messages(
    config: SeedConfig,
    conversations: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    agents: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate synthetic tickets (matching conversation/order owners) and replies."""
    rng = random.Random(config.seed + 500)
    orders_by_user: dict[Any, list[dict[str, Any]]] = {}
    for o in orders:
        orders_by_user.setdefault(o["user_id"], []).append(o)

    tickets: list[dict[str, Any]] = []
    ticket_messages: list[dict[str, Any]] = []
    t_msg_seq = 0

    for i in range(1, config.counts.tickets + 1):
        conv = conversations[(i - 1) % len(conversations)]
        user_id = conv["user_id"]
        user_orders = orders_by_user.get(user_id, [])
        linked_order = user_orders[0] if user_orders else None

        if i == 1:
            t_num = "TKT-DEMO-001"
            status = "open"
            assigned_agent_id = agents[0]["id"]
            reason = "damaged_product"
            resolved_at = None
        elif i == 2:
            t_num = "TKT-DEMO-002"
            status = "resolved"
            assigned_agent_id = agents[0]["id"]
            reason = "complaint"
            resolved_at = min(config.reference_time, conv["last_message_at"] + timedelta(hours=6))
        else:
            t_num = f"TKT-{config.seed}-{i:06d}"
            status = ("open", "in_progress", "resolved")[i % 3]
            assigned_agent_id = (
                None if (status == "open" and i % 4 == 0) else rng.choice(agents)["id"]
            )
            reason = _ESCALATION_REASONS[i % len(_ESCALATION_REASONS)]
            resolved_at = (
                min(config.reference_time, conv["last_message_at"] + timedelta(hours=4))
                if status == "resolved"
                else None
            )

        ticket_id = deterministic_uuid(config.seed, config.profile, "ticket", i)
        created_at = conv["last_message_at"]
        tickets.append(
            {
                "id": ticket_id,
                "ticket_number": t_num,
                "conversation_id": conv["id"],
                "user_id": user_id,
                "assigned_agent_id": assigned_agent_id,
                "order_id": linked_order["id"] if linked_order else None,
                "category": "complaints" if reason in {"damaged_product", "complaint"} else "other",
                "escalation_reason": reason,
                "ai_summary": f"Synthetic summary for {reason} escalated from conversation.",
                "status": status,
                "priority": "high" if reason == "damaged_product" else "normal",
                "created_at": created_at,
                "resolved_at": resolved_at,
            }
        )

        # 3-4 chronological replies per ticket (ensuring >= 1,500 for 500 tickets)
        reply_agent_id = assigned_agent_id or agents[0]["id"]
        turns = [
            (user_id, "customer", "Please review my escalated issue."),
            (reply_agent_id, "agent", "Hello, I am reviewing your order and conversation details."),
            (user_id, "customer", "Thank you for the quick response."),
        ]
        if status == "resolved" or i % 2 == 0:
            turns.append(
                (reply_agent_id, "agent", "Your issue has been resolved and updated in our system.")
            )

        for r_idx, (sender_id, sender_role, content) in enumerate(turns, start=1):
            t_msg_seq += 1
            ticket_messages.append(
                {
                    "id": deterministic_uuid(config.seed, config.profile, "ticket_msg", t_msg_seq),
                    "ticket_id": ticket_id,
                    "sender_id": sender_id,
                    "sender_role": sender_role,
                    "content": content,
                    "created_at": created_at + timedelta(minutes=r_idx * 15),
                }
            )

    return tickets, ticket_messages
