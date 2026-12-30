"""In-memory and PostgreSQL data quality validation for synthetic datasets."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.commerce import Order, OrderItem, Product, Refund
from app.models.conversation import Conversation, Feedback, Message, Ticket, TicketMessage
from app.models.user import Role, User
from app.seeding.config import SeedConfig

_VALID_ORDER_STATUSES = frozenset({"processing", "shipped", "delivered", "cancelled"})
_VALID_REFUND_STATUSES = frozenset({"requested", "approved", "processing", "completed", "rejected"})
_VALID_CONV_STATUSES = frozenset({"active", "resolved", "escalated"})
_VALID_TICKET_STATUSES = frozenset({"open", "in_progress", "resolved"})


@dataclass
class DataQualityReport:
    """Structured data quality verification summary."""

    counts: dict[str, int] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0

    @property
    def passed(self) -> bool:
        """Return True when zero validation failures occurred."""
        return len(self.failures) == 0


def validate_generated_dataset(
    config: SeedConfig,
    *,
    users: list[dict[str, Any]],
    products: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    order_items: list[dict[str, Any]],
    refunds: list[dict[str, Any]],
    conversations: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    ticket_messages: list[dict[str, Any]],
    feedback: list[dict[str, Any]],
) -> DataQualityReport:
    """Validate all invariants of an in-memory generated dataset."""
    failures: list[str] = []
    expected = config.counts
    total_users = expected.customers + expected.agents + expected.admins

    if len(users) != total_users:
        failures.append(f"Expected {total_users} users, got {len(users)}")
    if len({u["email"] for u in users}) != len(users):
        failures.append("Duplicate user emails detected")
    if not all(str(u["password_hash"]).startswith("$argon2") for u in users):
        failures.append("Non-Argon2 password hash detected")
    if len(products) != expected.products:
        failures.append(f"Expected {expected.products} products, got {len(products)}")
    if len({p["sku"] for p in products}) != len(products):
        failures.append("Duplicate product SKUs detected")
    if len(orders) != expected.orders:
        failures.append(f"Expected {expected.orders} orders, got {len(orders)}")
    if len({o["order_number"] for o in orders}) != len(orders):
        failures.append("Duplicate order numbers detected")
    if len(order_items) < expected.orders * 2:
        failures.append(f"Expected >= {expected.orders * 2} order_items, got {len(order_items)}")

    item_totals: dict[Any, Decimal] = {}
    for it in order_items:
        if it["quantity"] <= 0 or it["unit_price"] < Decimal("0"):
            failures.append(f"Invalid order item quantity/price: {it['id']}")
        item_totals[it["order_id"]] = (
            item_totals.get(it["order_id"], Decimal("0.00"))
            + Decimal(it["unit_price"]) * it["quantity"]
        )

    order_map = {o["id"]: o for o in orders}
    for o in orders:
        if o["status"] not in _VALID_ORDER_STATUSES:
            failures.append(f"Invalid order status: {o['status']}")
        if o["total_amount"] != item_totals.get(o["id"], Decimal("0.00")):
            failures.append(f"Order total mismatch for {o['order_number']}")
        if o["delivered_at"] is not None and o["delivered_at"] < o["ordered_at"]:
            failures.append(f"Impossible delivery timestamp on {o['order_number']}")

    refund_sum_by_order: dict[Any, Decimal] = {}
    for r in refunds:
        if r["status"] not in _VALID_REFUND_STATUSES:
            failures.append(f"Invalid refund status: {r['status']}")
        parent_order = order_map.get(r["order_id"])
        if parent_order is None or parent_order["user_id"] != r["user_id"]:
            failures.append(f"Refund ownership mismatch: {r['refund_number']}")
        if r["amount"] <= Decimal("0"):
            failures.append(f"Non-positive refund amount: {r['refund_number']}")
        refund_sum_by_order[r["order_id"]] = (
            refund_sum_by_order.get(r["order_id"], Decimal("0.00")) + r["amount"]
        )
        if parent_order and refund_sum_by_order[r["order_id"]] > parent_order["total_amount"]:
            failures.append(
                f"Cumulative refunds exceed order total for {parent_order['order_number']}"
            )
        if r["approved_at"] is not None and r["approved_at"] < r["requested_at"]:
            failures.append(f"Impossible refund approval timestamp: {r['refund_number']}")

    conv_map = {c["id"]: c for c in conversations}
    for c in conversations:
        if c["status"] not in _VALID_CONV_STATUSES:
            failures.append(f"Invalid conversation status: {c['status']}")
        if c["last_message_at"] < c["started_at"]:
            failures.append(f"Invalid conversation timestamps: {c['id']}")

    msg_map = {m["id"]: m for m in messages}
    for m in messages:
        if m["conversation_id"] not in conv_map:
            failures.append(f"Orphan message: {m['id']}")

    for t in tickets:
        if t["status"] not in _VALID_TICKET_STATUSES:
            failures.append(f"Invalid ticket status: {t['status']}")
        conv = conv_map.get(t["conversation_id"])
        if conv is None or conv["user_id"] != t["user_id"]:
            failures.append(f"Ticket conversation ownership mismatch: {t['ticket_number']}")
        if t["order_id"] is not None:
            ord_row = order_map.get(t["order_id"])
            if ord_row is None or ord_row["user_id"] != t["user_id"]:
                failures.append(f"Ticket order ownership mismatch: {t['ticket_number']}")

    for tm in ticket_messages:
        if tm["ticket_id"] not in {t["id"] for t in tickets}:
            failures.append(f"Orphan ticket_message: {tm['id']}")

    for fb in feedback:
        if fb["rating"] not in (-1, 1):
            failures.append(f"Invalid feedback rating: {fb['rating']}")
        m = msg_map.get(fb["message_id"])
        if m is None or conv_map[m["conversation_id"]]["user_id"] != fb["user_id"]:
            failures.append(f"Feedback ownership mismatch: {fb['id']}")

    return DataQualityReport(
        counts={
            "roles": 3,
            "users": len(users),
            "products": len(products),
            "orders": len(orders),
            "order_items": len(order_items),
            "refunds": len(refunds),
            "conversations": len(conversations),
            "messages": len(messages),
            "tickets": len(tickets),
            "ticket_messages": len(ticket_messages),
            "feedback": len(feedback),
        },
        failures=failures,
    )


async def validate_database_quality(db: AsyncSession) -> DataQualityReport:
    """Run SQL integrity and count checks directly against PostgreSQL."""
    failures: list[str] = []
    counts = {
        "roles": int(await db.scalar(select(func.count(Role.id))) or 0),
        "users": int(await db.scalar(select(func.count(User.id))) or 0),
        "products": int(await db.scalar(select(func.count(Product.id))) or 0),
        "orders": int(await db.scalar(select(func.count(Order.id))) or 0),
        "order_items": int(await db.scalar(select(func.count(OrderItem.id))) or 0),
        "refunds": int(await db.scalar(select(func.count(Refund.id))) or 0),
        "conversations": int(await db.scalar(select(func.count(Conversation.id))) or 0),
        "messages": int(await db.scalar(select(func.count(Message.id))) or 0),
        "tickets": int(await db.scalar(select(func.count(Ticket.id))) or 0),
        "ticket_messages": int(await db.scalar(select(func.count(TicketMessage.id))) or 0),
        "feedback": int(await db.scalar(select(func.count(Feedback.id))) or 0),
    }

    checks = [
        (
            "order_total_mismatch",
            """
            SELECT COUNT(*) FROM orders o
            JOIN (
                SELECT order_id, COALESCE(SUM(quantity * unit_price), 0) AS calc_total
                FROM order_items GROUP BY order_id
            ) oi ON oi.order_id = o.id
            WHERE o.total_amount <> oi.calc_total
            """,
        ),
        (
            "refund_exceeds_order_total",
            """
            SELECT COUNT(*) FROM orders o
            JOIN (
                SELECT order_id, SUM(amount) AS refund_total
                FROM refunds GROUP BY order_id
            ) r ON r.order_id = o.id
            WHERE r.refund_total > o.total_amount
            """,
        ),
        (
            "non_argon2_passwords",
            "SELECT COUNT(*) FROM users WHERE password_hash NOT LIKE '$argon2%'",
        ),
        (
            "feedback_ownership_mismatch",
            """
            SELECT COUNT(*) FROM feedback f
            JOIN messages m ON m.id = f.message_id
            JOIN conversations c ON c.id = m.conversation_id
            WHERE f.user_id <> c.user_id
            """,
        ),
    ]
    for label, sql in checks:
        bad = int(await db.scalar(text(sql)) or 0)
        if bad > 0:
            failures.append(f"{label}: {bad} invalid rows")

    return DataQualityReport(counts=counts, failures=failures)
