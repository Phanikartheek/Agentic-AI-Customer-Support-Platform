"""HTTP middleware for Request ID tracking and request duration logging."""

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import request_id_ctx

logger = logging.getLogger("supportiq.http")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Assigns a request ID to each request and logs request completion duration."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        raw_request_id = request.headers.get("X-Request-ID", "").strip()
        request_id = raw_request_id if 1 <= len(raw_request_id) <= 64 else str(uuid.uuid4())

        request.state.request_id = request_id
        token = request_id_ctx.set(request_id)
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            status_code = getattr(locals().get("response"), "status_code", 500)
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
