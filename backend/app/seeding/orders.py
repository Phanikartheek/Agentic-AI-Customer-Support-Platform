"""Synthetic order and order_item generation with exact Decimal reconciliation."""

import random
from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid

_CARRIERS = ("BlueDart", "Delhivery", "DTDC", "Xpressbees")


def generate_orders_and_items(
    config: SeedConfig,
    customers: list[dict[str, Any]],
    products: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate deterministic orders (including 13 demo scenarios) and reconciled items."""
    rng = random.Random(config.seed + 200)
    ref = config.reference_time
    maya_id = customers[0]["id"]
    arjun_id = customers[1]["id"]
    prod_by_sku = {p["sku"]: p for p in products}

    orders: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    item_seq = 0

    def _add_order(
        *,
        order_uuid_key: int | str,
        order_number: str,
        user_id: Any,
        status: str,
        ordered_at: Any,
        delivered_at: Any,
        estimated_delivery_at: Any,
        carrier: str | None,
        tracking_number: str | None,
        chosen_products: list[tuple[dict[str, Any], int]],
    ) -> None:
        nonlocal item_seq
        order_id = deterministic_uuid(config.seed, config.profile, "order", order_uuid_key)
        total = Decimal("0.00")
        for prod, qty in chosen_products:
            item_seq += 1
            unit_price = Decimal(prod["price"]).quantize(Decimal("0.01"))
            total += unit_price * qty
            items.append(
                {
                    "id": deterministic_uuid(config.seed, config.profile, "order_item", item_seq),
                    "order_id": order_id,
                    "product_id": prod["id"],
                    "quantity": qty,
                    "unit_price": unit_price,
                    "category_snapshot": prod["category"],
                }
            )
        orders.append(
            {
                "id": order_id,
                "order_number": order_number,
                "user_id": user_id,
                "status": status,
                "total_amount": total.quantize(Decimal("0.01")),
                "carrier": carrier,
                "tracking_number": tracking_number,
                "ordered_at": ordered_at,
                "delivered_at": delivered_at,
                "estimated_delivery_at": estimated_delivery_at,
            }
        )

    elec = prod_by_sku["SKU-DEMO-ELEC-01"]
    cloth = prod_by_sku["SKU-DEMO-CLOTH-01"]
    foot = prod_by_sku["SKU-DEMO-FOOT-01"]
    book = prod_by_sku["SKU-DEMO-BOOK-01"]
    digi = prod_by_sku["SKU-DEMO-DIGI-01"]

    # Deterministic Demo Scenarios 1-9 & 12-13
    demo_specs = [
        # 1. Delivered within return window (Clothing: 5d < 14d)
        (
            "ORD-DEMO-001",
            maya_id,
            "delivered",
            8,
            5,
            4,
            "Delhivery",
            "DLV-900001",
            [(cloth, 1), (foot, 1)],
        ),
        # 2. Delivered outside return window (Electronics: 10d > 7d)
        ("ORD-DEMO-002", maya_id, "delivered", 14, 10, 10, "BlueDart", "BD-900002", [(elec, 1)]),
        # 3. Shipped with tracking details
        ("ORD-DEMO-003", maya_id, "shipped", 2, None, -2, "DTDC", "DTDC-900003", [(book, 2)]),
        # 4. Cancelled order
        ("ORD-DEMO-004", maya_id, "cancelled", 6, None, None, None, None, [(cloth, 1)]),
        # 5. Delayed shipment (shipped, estimated_delivery_at already passed)
        ("ORD-DEMO-005", maya_id, "shipped", 9, None, 2, "Xpressbees", "XB-900005", [(foot, 1)]),
        # 6. Approved refund awaiting settlement (ordered 12d ago, delivered 9d ago)
        ("ORD-DEMO-006", maya_id, "delivered", 12, 9, 9, "Delhivery", "DLV-900006", [(cloth, 2)]),
        # 7. Completed refund
        ("ORD-DEMO-007", maya_id, "delivered", 25, 20, 20, "BlueDart", "BD-900007", [(elec, 1)]),
        # 8. Rejected refund
        ("ORD-DEMO-008", maya_id, "delivered", 30, 26, 26, "DTDC", "DTDC-900008", [(book, 1)]),
        # 9. Non-returnable digital product
        ("ORD-DEMO-009", maya_id, "delivered", 3, 3, 3, "Digital", "DIGI-900009", [(digi, 1)]),
        # 13. Separate customer (Arjun) order for ownership isolation tests
        (
            "ORD-DEMO-010",
            arjun_id,
            "delivered",
            6,
            3,
            3,
            "Delhivery",
            "DLV-900010",
            [(elec, 1), (cloth, 1)],
        ),
    ]

    for idx, (num, uid, st, ord_d, del_d, est_d, car, trk, prods) in enumerate(demo_specs, 1):
        ordered_at = ref - timedelta(days=ord_d)
        delivered_at = ref - timedelta(days=del_d) if del_d is not None else None
        est_at = ref - timedelta(days=est_d) if est_d is not None else None
        _add_order(
            order_uuid_key=f"demo_{idx}",
            order_number=num,
            user_id=uid,
            status=st,
            ordered_at=ordered_at,
            delivered_at=delivered_at,
            estimated_delivery_at=est_at,
            carrier=car,
            tracking_number=trk,
            chosen_products=prods,
        )

    # Bulk orders (each has 2-3 items so >= 2x order_items guaranteed)
    statuses = ("delivered", "delivered", "delivered", "shipped", "processing", "cancelled")
    for i in range(len(demo_specs) + 1, config.counts.orders + 1):
        cust = customers[(i - 1) % len(customers)]
        st = rng.choice(statuses)
        ordered_at = ref - timedelta(days=rng.randint(1, 90), hours=rng.randint(0, 23))
        delivered_at = None
        est_at = None
        carrier = None
        tracking = None

        if st == "delivered":
            transit = rng.randint(1, 5)
            delivered_at = min(ref, ordered_at + timedelta(days=transit))
            est_at = delivered_at
            carrier = rng.choice(_CARRIERS)
            tracking = f"{carrier[:3].upper()}-{config.seed}{i:06d}"
        elif st == "shipped":
            is_delayed = i % 5 == 0
            est_at = (
                ordered_at + timedelta(days=2)
                if is_delayed
                else ref + timedelta(days=rng.randint(1, 4))
            )
            carrier = rng.choice(_CARRIERS)
            tracking = f"{carrier[:3].upper()}-{config.seed}{i:06d}"
        elif st == "processing":
            est_at = ref + timedelta(days=rng.randint(3, 6))

        n_items = 2 if i % 2 == 0 else 3
        chosen = [(rng.choice(products), rng.randint(1, 3)) for _ in range(n_items)]
        _add_order(
            order_uuid_key=i,
            order_number=f"ORD-{config.seed}-{i:06d}",
            user_id=cust["id"],
            status=st,
            ordered_at=ordered_at,
            delivered_at=delivered_at,
            estimated_delivery_at=est_at,
            carrier=carrier,
            tracking_number=tracking,
            chosen_products=chosen,
        )

    return orders, items
