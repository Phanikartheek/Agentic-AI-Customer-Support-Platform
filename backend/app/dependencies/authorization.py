"""Reusable FastAPI RBAC and resource ownership authorization dependencies."""

import uuid
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_user
from app.core.permissions import Permission, RoleName
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models.commerce import Order, Refund
from app.models.user import User
from app.services.authorization_service import (
    OwnedResourceType,
    authorize_permissions,
    authorize_roles,
    get_authorized_order_by_number,
    get_authorized_refund_by_number,
    get_authorized_resource,
)


def _request_context(request: Request) -> tuple[Any, str | None, str | None]:
    session_factory = getattr(request.app.state, "db_session_factory", None)
    request_id = getattr(request.state, "request_id", None)
    ip_address = get_client_ip(request)
    return session_factory, request_id, ip_address


def require_roles(
    *allowed_roles: RoleName | str,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Dependency factory enforcing that current_user has one of allowed_roles."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        session_factory, request_id, ip_address = _request_context(request)
        return await authorize_roles(
            current_user,
            allowed_roles,
            session_factory=session_factory,
            resource_type="endpoint",
            resource_id=request.url.path,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency


def require_permissions(
    *required_permissions: Permission,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Dependency factory enforcing that current_user holds all required_permissions."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        session_factory, request_id, ip_address = _request_context(request)
        return await authorize_permissions(
            current_user,
            required_permissions,
            session_factory=session_factory,
            resource_type="endpoint",
            resource_id=request.url.path,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency


require_customer = require_roles(RoleName.CUSTOMER)
require_agent_or_admin = require_roles(RoleName.AGENT, RoleName.ADMIN)
require_admin = require_roles(RoleName.ADMIN)


def require_resource_owner(
    resource_type: OwnedResourceType,
    *,
    param_name: str = "resource_id",
) -> Callable[..., Coroutine[Any, Any, Any]]:
    """Dependency factory enforcing strict customer ownership on a path resource ID."""
    return require_owner_or_allowed_roles(
        resource_type,
        allowed_roles=(),
        param_name=param_name,
    )


def require_customer_resource_owner(
    resource_type: OwnedResourceType,
    *,
    param_name: str = "resource_id",
) -> Callable[..., Coroutine[Any, Any, Any]]:
    """Dependency enforcing BOTH customer role and strict resource ownership."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(require_customer)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> Any:
        raw_id = request.path_params.get(param_name)
        try:
            resource_id = uuid.UUID(str(raw_id))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested resource was not found.",
            ) from exc

        session_factory, request_id, ip_address = _request_context(request)
        return await get_authorized_resource(
            db,
            resource_type=resource_type,
            resource_id=resource_id,
            current_user=current_user,
            allowed_roles=(),
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency


def require_order_owner_by_number(
    param_name: str = "order_number",
) -> Callable[..., Coroutine[Any, Any, Order]]:
    """Dependency enforcing customer role and ownership by order_number."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(require_customer)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> Order:
        order_number = str(request.path_params.get(param_name, "")).strip()
        session_factory, request_id, ip_address = _request_context(request)
        return await get_authorized_order_by_number(
            db,
            order_number=order_number,
            current_user=current_user,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency


def require_refund_owner_by_number(
    param_name: str = "refund_number",
) -> Callable[..., Coroutine[Any, Any, Refund]]:
    """Dependency enforcing customer role and ownership by refund_number."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(require_customer)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> Refund:
        refund_number = str(request.path_params.get(param_name, "")).strip()
        session_factory, request_id, ip_address = _request_context(request)
        return await get_authorized_refund_by_number(
            db,
            refund_number=refund_number,
            current_user=current_user,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency


def require_owner_or_allowed_roles(
    resource_type: OwnedResourceType,
    *,
    allowed_roles: tuple[RoleName | str, ...],
    param_name: str = "resource_id",
) -> Callable[..., Coroutine[Any, Any, Any]]:
    """Dependency factory allowing resource owner OR explicitly permitted roles."""

    async def _dependency(
        request: Request,
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> Any:
        raw_id = request.path_params.get(param_name)
        try:
            resource_id = uuid.UUID(str(raw_id))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested resource was not found.",
            ) from exc

        session_factory, request_id, ip_address = _request_context(request)
        return await get_authorized_resource(
            db,
            resource_type=resource_type,
            resource_id=resource_id,
            current_user=current_user,
            allowed_roles=allowed_roles,
            session_factory=session_factory,
            request_id=request_id,
            ip_address=ip_address,
        )

    return _dependency
