"""Synthetic ShopEase product catalog generation across all supported categories."""

import random
from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.seeding.config import SeedConfig, deterministic_uuid

_CATEGORY_TEMPLATES: dict[str, list[tuple[str, int, int, bool]]] = {
    "electronics": [
        ("Noise-Cancelling Wireless Headphones", 2499, 14999, True),
        ("USB-C Fast Charging Power Bank 20000mAh", 1299, 3499, True),
        ("Smart Fitness Watch AMOLED", 2999, 9999, True),
        ("Mechanical Wireless Keyboard", 3499, 8999, True),
    ],
    "books": [
        ("Practical AI Engineering Handbook", 499, 1299, True),
        ("Distributed Systems Design Patterns", 599, 1499, True),
        ("Modern Indian Culinary Stories", 349, 899, True),
    ],
    "clothing": [
        ("Organic Cotton Crewneck T-Shirt", 499, 1299, True),
        ("Slim Fit Stretch Chinos", 1199, 2499, True),
        ("Lightweight Linen Casual Shirt", 999, 2199, True),
    ],
    "footwear": [
        ("Cushioned Running Sneakers", 1999, 5499, True),
        ("Classic Leather Loafers", 2299, 4999, True),
        ("All-Weather Walking Sandals", 899, 1999, True),
    ],
    "digital": [
        ("ShopEase E-Gift Voucher INR 1000", 1000, 1000, False),
        ("Cloud Productivity Suite 1-Year Key", 1499, 2999, False),
        ("Digital Photography Masterclass", 799, 1999, False),
    ],
    "other": [
        ("Insulated Stainless Steel Flask 1L", 599, 1299, True),
        ("Personal Grooming Trimmer Kit (Hygiene)", 999, 2499, False),
        ("Ergonomic Laptop Stand Aluminum", 1199, 2799, True),
    ],
}

DEMO_PRODUCTS: list[tuple[str, str, str, Decimal, bool, dict[str, Any]]] = [
    (
        "SKU-DEMO-ELEC-01",
        "ShopEase Studio ANC Headphones",
        "electronics",
        Decimal("4999.00"),
        True,
        {"warranty_months": 12, "bluetooth": "5.3", "return_window_days": 7},
    ),
    (
        "SKU-DEMO-CLOTH-01",
        "ShopEase Everyday Cotton Kurta",
        "clothing",
        Decimal("1299.00"),
        True,
        {"fabric": "100% Cotton", "return_window_days": 14},
    ),
    (
        "SKU-DEMO-FOOT-01",
        "ShopEase Metro Running Shoes",
        "footwear",
        Decimal("2999.00"),
        True,
        {"sole": "EVA", "return_window_days": 14},
    ),
    (
        "SKU-DEMO-BOOK-01",
        "ShopEase Python Architecture Guide",
        "books",
        Decimal("799.00"),
        True,
        {"pages": 420, "format": "Paperback", "return_window_days": 7},
    ),
    (
        "SKU-DEMO-DIGI-01",
        "ShopEase Digital Gift Card INR 1500",
        "digital",
        Decimal("1500.00"),
        False,
        {"delivery": "instant_email", "return_window_days": 0},
    ),
]


def generate_products(config: SeedConfig) -> list[dict[str, Any]]:
    """Generate deterministic synthetic products with INR pricing and category rules."""
    rng = random.Random(config.seed + 100)
    products: list[dict[str, Any]] = []
    categories = list(_CATEGORY_TEMPLATES.keys())

    for idx, (sku, name, cat, price, returnable, specs) in enumerate(DEMO_PRODUCTS, start=1):
        products.append(
            {
                "id": deterministic_uuid(config.seed, config.profile, "demo_product", idx),
                "sku": sku,
                "name": name,
                "category": cat,
                "price": price,
                "is_returnable": returnable,
                "specs_json": specs,
                "stock_qty": 100,
                "created_at": config.reference_time - timedelta(days=180),
            }
        )

    for i in range(len(DEMO_PRODUCTS) + 1, config.counts.products + 1):
        cat = categories[(i - 1) % len(categories)]
        base_name, min_p, max_p, returnable = rng.choice(_CATEGORY_TEMPLATES[cat])
        price = Decimal(rng.randint(min_p, max_p)).quantize(Decimal("0.01"))
        products.append(
            {
                "id": deterministic_uuid(config.seed, config.profile, "product", i),
                "sku": f"SKU-{config.seed}-{i:05d}",
                "name": f"{base_name} #{i}",
                "category": cat,
                "price": price,
                "is_returnable": returnable,
                "specs_json": {"category": cat, "synthetic_edition": i % 5 + 1},
                "stock_qty": rng.randint(0, 250),
                "created_at": config.reference_time - timedelta(days=rng.randint(30, 300)),
            }
        )

    return products
