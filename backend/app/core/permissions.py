"""Centralized RBAC role and permission definitions (deny-by-default)."""

from collections.abc import Iterable
from enum import StrEnum


class RoleName(StrEnum):
    """Supported SupportIQ RBAC roles."""

    CUSTOMER = "customer"
    AGENT = "agent"
    ADMIN = "admin"


class Permission(StrEnum):
    """Explicit fine-grained permissions for SupportIQ operations."""

    PROFILE_READ_OWN = "profile:read_own"
    ORDER_READ_OWN = "order:read_own"
    REFUND_READ_OWN = "refund:read_own"
    CONVERSATION_READ_OWN = "conversation:read_own"
    CONVERSATION_WRITE_OWN = "conversation:write_own"
    FEEDBACK_WRITE_OWN = "feedback:write_own"
    TICKET_READ_OWN = "ticket:read_own"
    TICKET_REPLY_OWN = "ticket:reply_own"
    TICKET_READ_ESCALATED = "ticket:read_escalated"
    TICKET_REPLY_ESCALATED = "ticket:reply_escalated"
    TICKET_RESOLVE = "ticket:resolve"
    KB_MANAGE = "kb:manage"
    EVAL_RUN = "eval:run"


ROLE_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.CUSTOMER: frozenset(
        {
            Permission.PROFILE_READ_OWN,
            Permission.ORDER_READ_OWN,
            Permission.REFUND_READ_OWN,
            Permission.CONVERSATION_READ_OWN,
            Permission.CONVERSATION_WRITE_OWN,
            Permission.FEEDBACK_WRITE_OWN,
            Permission.TICKET_READ_OWN,
            Permission.TICKET_REPLY_OWN,
        }
    ),
    RoleName.AGENT: frozenset(
        {
            Permission.PROFILE_READ_OWN,
            Permission.TICKET_READ_ESCALATED,
            Permission.TICKET_REPLY_ESCALATED,
            Permission.TICKET_RESOLVE,
        }
    ),
    RoleName.ADMIN: frozenset(
        {
            Permission.PROFILE_READ_OWN,
            Permission.TICKET_READ_ESCALATED,
            Permission.TICKET_REPLY_ESCALATED,
            Permission.TICKET_RESOLVE,
            Permission.KB_MANAGE,
            Permission.EVAL_RUN,
        }
    ),
}


def has_role(role_name: str, allowed_roles: Iterable[RoleName | str]) -> bool:
    """Return True only if role_name is a known role in allowed_roles (deny by default)."""
    try:
        resolved = RoleName(role_name)
    except ValueError:
        return False
    allowed = {RoleName(r) for r in allowed_roles}
    return resolved in allowed


def has_permission(role_name: str, permission: Permission) -> bool:
    """Return True only if role_name explicitly grants permission (deny by default)."""
    try:
        resolved = RoleName(role_name)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(resolved, frozenset())
