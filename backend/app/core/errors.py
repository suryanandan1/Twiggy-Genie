"""One error format for the whole API, and the handlers that produce it.

Every error response looks like this::

    {
      "error": {
        "code": "not_found",              # stable, machine-readable
        "message": "Restaurant not found", # safe to show to a user
        "details": [...],                  # optional, e.g. which field failed
        "request_id": "3f2a..."            # quote this when reporting a bug
      }
    }

Services raise ``AppError`` (or a subclass added in later phases) when a
request cannot be completed. Route handlers do not build error responses
themselves.
"""

import logging
from collections.abc import Iterable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.middleware import REQUEST_ID_HEADER
from app.schemas.errors import ErrorBody, ErrorResponse, FieldErrorDetail

logger = logging.getLogger(__name__)


class AppError(Exception):
    """An expected failure whose message is safe to show to the client."""

    status_code: int = 400
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: list[Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details
        # Extra response headers, e.g. WWW-Authenticate (401) or Retry-After (429).
        self.headers = headers


_HTTP_STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "too_many_requests",
}


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = _request_id(request)
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details, request_id=request_id)
    )
    response_headers = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json", exclude_none=True),
        headers=response_headers,
    )


async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return _error_response(
        request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
        headers=exc.headers,
    )


def field_error_details(errors: Iterable[Any]) -> list[dict[str, str]]:
    """Pydantic errors as safe details: location, message and type only. The
    submitted value ("input") is left out so a password or token is never
    echoed back. Shared by the REST API and the MCP server."""
    return [
        FieldErrorDetail(
            field=".".join(str(part) for part in error.get("loc", ())),
            message=str(error.get("msg", "Invalid value")),
            type=str(error.get("type", "value_error")),
        ).model_dump()
        for error in errors
    ]


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = field_error_details(exc.errors())
    return _error_response(
        request,
        status_code=422,
        code="validation_error",
        message="The request is invalid. Check the details and try again.",
        details=details,
    )


async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return _error_response(
        request,
        status_code=exc.status_code,
        code=_HTTP_STATUS_CODES.get(exc.status_code, "http_error"),
        message=message,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Full details go to the server log only. The client gets a generic
    # message, so stack traces, SQL or file paths never leak out.
    logger.error(
        "unhandled exception",
        exc_info=exc,
        extra={"method": request.method, "path": request.url.path},
    )
    return _error_response(
        request,
        status_code=500,
        code="internal_error",
        message="Something went wrong on our side. Please try again.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unexpected_error)
