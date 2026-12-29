"""Synthetic refund generation with deterministic settlement math and order caps."""

import random
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid

_REJECTION_REASONS = (
    "Return window expired for electronics (7-day category limit).",
    "Digital product is non-returnable per ShopEase policy.",
    "Item returned without original accessories after inspection.",
)


def add_business_days(start: datetime, business_days: int) -> datetime:
    """Advance a timestamp by N business days (Monday-Friday)."""
    current = start
    added = 0
    while added < business_days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def generate_refunds(
    config: SeedConfig,
    orders: list[dict[str, Any]],
    agents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Generate deterministic synthetic refunds respecting order totals and settlement SLAs."""
    rng = random.Random(config.seed + 300)
    ref = config.reference_time
    order_by_num = {o["order_number"]: o for o in orders}
    remaining_by_order: dict[Any, Decimal] = {o["id"]: Decimal(o["total_amount"]) for o in orders}

    refunds: list[dict[str, Any]] = []

    def _add_refund(
        *,
        uuid_key: int | str,
        refund_number: str,
        order: dict[str, Any],
        amount: Decimal,
        status: str,
        reason: str,
        requested_at: datetime,
        approved_at: datetime | None,
        expected_settlement_at: datetime | None,
        approved_by_agent_id: Any,
    ) -> None:
        remaining_by_order[order["id"]] -= amount
        refunds.append(
            {
                "id": deterministic_uuid(config.seed, config.profile, "refund", uuid_key),
                "refund_number": refund_number,
                "order_id": order["id"],
                "user_id": order["user_id"],
                "amount": amount.quantize(Decimal("0.01")),
                "status": status,
                "reason": reason,
                "approved_by_agent_id": approved_by_agent_id,
                "requested_at": requested_at,
                "approved_at": approved_at,
                "expected_settlement_at": expected_settlement_at,
            }
        )

    demo_agent_id = agents[0]["id"]

    # Scenario 6: Approved refund awaiting settlement (5-7 business days)
    ord_006 = order_by_num["ORD-DEMO-006"]
    req_006 = ord_006["delivered_at"] + timedelta(days=1)
    app_006 = req_006 + timedelta(days=1)
    _add_refund(
        uuid_key="demo_1",
        refund_number="REF-DEMO-001",
        order=ord_006,
        amount=Decimal(ord_006["total_amount"]),
        status="approved",
        reason="Size mismatch on kurta.",
        requested_at=req_006,
        approved_at=app_006,
        expected_settlement_at=add_business_days(app_006, 6),
        approved_by_agent_id=demo_agent_id,
    )

    # Scenario 7: Completed refund
    ord_007 = order_by_num["ORD-DEMO-007"]
    req_007 = ord_007["delivered_at"] + timedelta(days=2)
    app_007 = req_007 + timedelta(days=1)
    _add_refund(
        uuid_key="demo_2",
        refund_number="REF-DEMO-002",
        order=ord_007,
        amount=Decimal(ord_007["total_amount"]),
        status="completed",
        reason="Defective audio jack.",
        requested_at=req_007,
        approved_at=app_007,
        expected_settlement_at=add_business_days(app_007, 5),
        approved_by_agent_id=demo_agent_id,
    )

    # Scenario 8: Rejected refund
    ord_008 = order_by_num["ORD-DEMO-008"]
    req_008 = ord_008["delivered_at"] + timedelta(days=12)
    _add_refund(
        uuid_key="demo_3",
        refund_number="REF-DEMO-003",
        order=ord_008,
        amount=Decimal(ord_008["total_amount"]),
        status="rejected",
        reason=_REJECTION_REASONS[0],
        requested_at=req_008,
        approved_at=None,
        expected_settlement_at=None,
        approved_by_agent_id=None,
    )

    eligible_orders = [
        o
        for o in orders
        if o["status"] == "delivered" and not o["order_number"].startswith("ORD-DEMO-")
    ]
    if not eligible_orders:
        eligible_orders = [o for o in orders if o["total_amount"] > Decimal("0")]

    statuses = ("requested", "approved", "processing", "completed", "rejected")
    idx = 0
    attempts = 0
    while len(refunds) < config.counts.refunds and attempts < config.counts.refunds * 10:
        attempts += 1
        order = eligible_orders[idx % len(eligible_orders)]
        idx += 1
        avail = remaining_by_order[order["id"]]
        if avail < Decimal("1.00"):
            continue

        fraction = Decimal("1.0") if idx % 3 != 0 else Decimal("0.5")
        amount = (avail * fraction).quantize(Decimal("0.01"))
        if amount <= Decimal("0.00"):
            continue

        st = statuses[len(refunds) % len(statuses)]
        base_dt = order["delivered_at"] or order["ordered_at"]
        requested_at = min(ref - timedelta(hours=2), base_dt + timedelta(days=rng.randint(1, 5)))
        if requested_at < base_dt:
            requested_at = base_dt

        approved_at = None
        expected_settlement_at = None
        agent_id = None
        reason = "Customer requested return refund."

        if st in {"approved", "processing", "completed"}:
            approved_at = min(ref, requested_at + timedelta(days=1))
            expected_settlement_at = add_business_days(approved_at, rng.randint(5, 7))
            agent_id = rng.choice(agents)["id"]
        elif st == "rejected":
            reason = rng.choice(_REJECTION_REASONS)

        _add_refund(
            uuid_key=len(refunds) + 1,
            refund_number=f"REF-{config.seed}-{len(refunds) + 1:06d}",
            order=order,
            amount=amount,
            status=st,
            reason=reason,
            requested_at=requested_at,
            approved_at=approved_at,
            expected_settlement_at=expected_settlement_at,
            approved_by_agent_id=agent_id,
        )

    return refunds
