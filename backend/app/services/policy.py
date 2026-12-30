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
        if delivered_utc and delivered_utc <= now
        else None
    )
    eligible = False
    if damaged:
        reason = "Damage requires human review."
    elif status != "delivered" or days is None:
        reason = "Delivery has not been confirmed."
    elif not window:
        reason = "This item is non-returnable."
    else:
        eligible = days <= window
        reason = f"Item is {'within' if eligible else 'outside'} the {window}-day return window."
    return dict(
        category=category,
        window_days=window,
        days_since_delivery=days,
        eligible=eligible,
        requires_human_review=damaged,
        reason=reason,
    )
