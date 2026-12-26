"""Safe exception handlers that never expose stack traces or sensitive details."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.error import ErrorDetail, ErrorResponse

logger = logging.getLogger("supportiq.errors")


def _get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error_headers(
    request_id: str | None, extra_headers: dict[str, str] | None = None
) -> dict[str, str]:
    headers: dict[str, str] = {}
    if extra_headers:
        headers.update(extra_headers)
    if request_id:
        headers["X-Request-ID"] = request_id
    return headers


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global HTTP, validation, and fallback exception handlers."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = _get_request_id(request)
        code = "NOT_FOUND" if exc.status_code == status.HTTP_404_NOT_FOUND else "HTTP_ERROR"
        message = (
            "The requested resource was not found."
            if exc.status_code == status.HTTP_404_NOT_FOUND
            else str(exc.detail)
        )
        payload = ErrorResponse(
            error=ErrorDetail(code=code, message=message, request_id=request_id)
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=payload.model_dump(),
            headers=_error_headers(request_id, dict(exc.headers) if exc.headers else None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        request_id = _get_request_id(request)
        payload = ErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                request_id=request_id,
            )
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=payload.model_dump(),
            headers=_error_headers(request_id),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = _get_request_id(request)
        logger.error(
            "Unhandled internal error: %s",
            type(exc).__name__,
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
            },
        )
        payload = ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
                request_id=request_id,
            )
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload.model_dump(),
            headers=_error_headers(request_id),
        )
