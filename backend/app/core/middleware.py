"""HTTP middleware for Request ID tracking and request duration logging."""

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import request_id_ctx
from app.core.metrics import metrics_registry

logger = logging.getLogger("supportiq.http")
_VALID_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def resolve_request_id(raw_request_id: str | None) -> str:
    """Return validated incoming request ID or generate a fresh UUID4."""
    if raw_request_id:
        candidate = raw_request_id.strip()
        if _VALID_REQUEST_ID_PATTERN.fullmatch(candidate):
            return candidate
    return str(uuid.uuid4())


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Assigns a validated request ID to each request and logs completion duration."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = resolve_request_id(request.headers.get("X-Request-ID"))

        request.state.request_id = request_id
        token = request_id_ctx.set(request_id)
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            status_code = getattr(locals().get("response"), "status_code", 500)
            metrics_registry.observe_http(
                request.method, request.url.path, status_code, duration_ms / 1000.0
            )
            logger.info(
                "HTTP request processed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = request_id
        return response
