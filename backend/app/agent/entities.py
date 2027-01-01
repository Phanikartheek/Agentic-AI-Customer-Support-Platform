"""Deterministic entity extraction and multi-turn context resolution."""

import re
from dataclasses import dataclass

_ORDER_RE = re.compile(r"\bORD-[A-Z0-9-]{3,32}\b", re.IGNORECASE)
_REFUND_RE = re.compile(r"\bREF-[A-Z0-9-]{3,32}\b", re.IGNORECASE)
_DAMAGE_RE = re.compile(
    r"\b(damaged?|broken|cracked|defective|scratched|torn|shattered|ayyindi)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ExtractedEntities:
    """Entities extracted from current turn and prior conversation context."""

    order_number: str | None = None
    refund_number: str | None = None
    is_damaged: bool = False
    resolved_from_history: bool = False


def extract_entities(
    current_message: str,
    history_messages: list[str] | None = None,
) -> ExtractedEntities:
    """Extract order/refund identifiers and damage signals with history fallback."""
    order_match = _ORDER_RE.search(current_message)
    refund_match = _REFUND_RE.search(current_message)
    is_damaged = bool(_DAMAGE_RE.search(current_message))

    order_num = order_match.group(0).upper() if order_match else None
    refund_num = refund_match.group(0).upper() if refund_match else None
    from_history = False

    if history_messages and (order_num is None or refund_num is None):
        for past in reversed(history_messages):
            if order_num is None:
                past_order = _ORDER_RE.search(past)
                if past_order:
                    order_num = past_order.group(0).upper()
                    from_history = True
            if refund_num is None:
                past_refund = _REFUND_RE.search(past)
                if past_refund:
                    refund_num = past_refund.group(0).upper()
                    from_history = True
            if order_num is not None and refund_num is not None:
                break

    return ExtractedEntities(
        order_number=order_num,
        refund_number=refund_num,
        is_damaged=is_damaged,
        resolved_from_history=from_history,
    )
