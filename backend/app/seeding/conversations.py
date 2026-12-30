"""Template-based synthetic multi-turn conversations and messages."""

import random
from datetime import timedelta
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid

_CONVERSATION_TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "order_tracking": [
        ("customer", "Hi, can you tell me where my order is right now?"),
        ("ai", "I can help check your order status. Looking up your verified order details now."),
        ("customer", "Thanks, I need it before the weekend."),
        ("ai", "Your shipment is on the way with your assigned carrier and tracking number."),
        ("customer", "Got it, thank you!"),
        ("ai", "You are welcome! Let me know if you need anything else."),
    ],
    "delayed_order": [
        ("customer", "My package was supposed to arrive two days ago and still has not arrived."),
        ("ai", "I understand how frustrating a delivery delay can be. Let me check your shipment."),
        ("customer", "Is it stuck at the hub?"),
        ("ai", "It shows a carrier delay past the estimated delivery date. Escalating if needed."),
        ("customer", "Please keep me updated."),
    ],
    "refund_status": [
        ("customer", "Where is my refund? It was approved earlier this week."),
        ("ai", "Let me check your refund status in our system."),
        ("customer", "How many days does it take to reach my bank?"),
        ("ai", "Approved refunds settle within 5-7 business days after approval."),
        ("customer", "Okay, I will wait for the settlement window."),
    ],
    "return_eligibility": [
        ("customer", "Can I return the item I received last week?"),
        (
            "ai",
            "ShopEase offers a 14-day default return window, with 7 days for electronics/books.",
        ),
        ("customer", "Mine is clothing, delivered 5 days ago."),
        ("ai", "Clothing has a 14-day return window, so your item is within the eligible period."),
        ("customer", "Thanks for confirming!"),
    ],
    "damaged_product": [
        ("customer", "My headphones arrived with a cracked earcup."),
        ("ai", "I am sorry to hear your item arrived damaged. Damaged items require human review."),
        ("customer", "Can I get a replacement or refund?"),
        ("ai", "I have created an escalated support ticket so an agent can review and assist you."),
        ("customer", "Thank you for escalating quickly."),
    ],
    "wrong_product": [
        ("customer", "I ordered running shoes but received sandals instead."),
        ("ai", "I apologize for the wrong item delivered. I am escalating this to a human agent."),
        ("customer", "Please arrange a pickup soon."),
        ("ai", "A support specialist will reply to your ticket with next steps shortly."),
        ("customer", "Okay, waiting for the agent."),
    ],
    "complaint": [
        ("customer", "This is the second time my delivery was mishandled. Very disappointed."),
        ("ai", "I sincerely apologize for this experience and am escalating your complaint."),
        ("customer", "I want a senior agent to review this."),
        (
            "ai",
            "Your ticket has been queued for human agent review with full conversation context.",
        ),
        ("customer", "Thanks."),
    ],
    "escalation": [
        ("customer", "Please connect me to a human support agent."),
        ("ai", "Certainly. I am creating a support ticket and routing your chat to an agent."),
        ("customer", "How soon will they reply?"),
        ("ai", "An agent will review your conversation summary and respond in the ticket thread."),
        ("customer", "Understood."),
    ],
}


def generate_conversations_and_messages(
    config: SeedConfig,
    customers: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate synthetic multi-turn conversations and chronological messages."""
    rng = random.Random(config.seed + 400)
    ref = config.reference_time
    topics = list(_CONVERSATION_TEMPLATES.keys())

    conversations: list[dict[str, Any]] = []
    messages: list[dict[str, Any]] = []
    conv_topics: list[dict[str, Any]] = []
    msg_seq = 0

    for i in range(1, config.counts.conversations + 1):
        # First 2 conversations belong to Maya (cust_a) for demo tickets 10 & 11
        cust = customers[0] if i <= 2 else customers[(i - 1) % len(customers)]
        if i == 1:
            topic = "damaged_product"
            status = "escalated"
        elif i == 2:
            topic = "complaint"
            status = "resolved"
        else:
            topic = topics[(i - 1) % len(topics)]
            status = (
                "escalated"
                if topic in {"damaged_product", "wrong_product", "complaint", "escalation"}
                else rng.choice(("active", "resolved"))
            )

        started_at = ref - timedelta(days=rng.randint(1, 25), hours=rng.randint(0, 12))
        turns = _CONVERSATION_TEMPLATES[topic]
        conv_id = deterministic_uuid(config.seed, config.profile, "conversation", i)

        last_msg_at = started_at
        ai_msg_ids: list[Any] = []
        for turn_idx, (sender_type, content) in enumerate(turns):
            msg_seq += 1
            created_at = started_at + timedelta(minutes=turn_idx * 2)
            last_msg_at = created_at
            msg_id = deterministic_uuid(config.seed, config.profile, "message", msg_seq)
            if sender_type == "ai":
                ai_msg_ids.append(msg_id)
            messages.append(
                {
                    "id": msg_id,
                    "conversation_id": conv_id,
                    "sender_type": sender_type,
                    "content": content,
                    "citations_json": (
                        [{"doc": "return_policy", "chunk": 0}]
                        if sender_type == "ai" and topic == "return_eligibility"
                        else None
                    ),
                    "client_message_uuid": deterministic_uuid(
                        config.seed, config.profile, "client_msg", msg_seq
                    )
                    if sender_type == "customer"
                    else None,
                    "created_at": created_at,
                }
            )

        conv_row = {
            "id": conv_id,
            "user_id": cust["id"],
            "status": status,
            "started_at": started_at,
            "last_message_at": last_msg_at,
            "expires_at": last_msg_at + timedelta(days=30),
        }
        conversations.append(conv_row)
        conv_topics.append({"conv": conv_row, "topic": topic, "ai_msg_ids": ai_msg_ids})

    return conversations, messages, conv_topics
