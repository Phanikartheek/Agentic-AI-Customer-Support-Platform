from datetime import datetime, timedelta


def add_business_days(start: datetime, business_days: int) -> datetime:
    """Advance a timestamp by N business days (Monday-Friday)."""
    current = start
    added = 0
    while added < business_days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


_STATUS_REJECTION_REASONS: dict[str, str] = {
    "cancelled": "Order has been cancelled and cannot be returned.",
    "processing": "Order has not been delivered yet.",
    "pending": "Order has not been delivered yet.",
    "shipped": "Order is in transit and cannot be returned yet.",
    "returned": "Order has already been returned.",
}


def return_check(
    category: str,
    returnable: bool,
    status: str,
    delivered: datetime | None,
    damaged: bool,
    now: datetime,
) -> dict:
    """Use UTC calendar days, including the final day of the window."""
    category = category.strip().casefold()
    normalized_status = status.strip().casefold()
    window = (
        0
        if not returnable or category == "digital"
        else 7
        if category in {"electronics", "books"}
        else 14
    )
    delivered_utc = (
        delivered.replace(tzinfo=now.tzinfo)
        if delivered and delivered.tzinfo is None
        else delivered
    )
    days = (
        (now.date() - delivered_utc.astimezone(now.tzinfo).date()).days
        if normalized_status == "delivered" and delivered_utc and delivered_utc <= now
        else None
    )
    eligible = False
    if normalized_status in _STATUS_REJECTION_REASONS:
        reason = _STATUS_REJECTION_REASONS[normalized_status]
    elif normalized_status != "delivered":
        reason = (
            f"Order with status '{normalized_status or 'unknown'}' cannot be returned "
            "because it has not been delivered."
        )
    elif damaged:
        reason = "Damage requires human review."
    elif days is None:
        reason = "Delivery has not been confirmed because the delivery date is missing or invalid."
    elif not window:
        reason = "This item is non-returnable."
    else:
        eligible = days <= window
        if eligible:
            reason = (
                f"Item is within the {window}-day return window "
                "(subject to standard product condition verification)."
            )
        else:
            reason = f"Item is outside the {window}-day return window."
    return dict(
        category=category,
        window_days=window,
        days_since_delivery=days,
        eligible=eligible,
        requires_human_review=damaged,
        reason=reason,
    )
