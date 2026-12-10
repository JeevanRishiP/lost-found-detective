"""Domain exceptions and RFC 7807 Problem Details handlers."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger, request_id_var

logger = get_logger(__name__)

_PROBLEM_MEDIA_TYPE = "application/problem+json"


class AppError(Exception):
    """Base application error serialized to RFC 7807 application/problem+json."""

    def __init__(
        self,
        *,
        status_code: int,
        title: str,
        detail: str,
        error_type: str = "about:blank",
        field_errors: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.error_type = error_type
        self.field_errors = field_errors or []
        self.headers = headers or {}


class BadRequestError(AppError):
    """HTTP 400 malformed or invalid input error."""

    def __init__(
        self,
        detail: str,
        *,
        title: str = "Bad Request",
        field_errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(
            status_code=400,
            title=title,
            detail=detail,
            error_type="https://httpstatuses.io/400",
            field_errors=field_errors,
        )


class InvalidImageError(BadRequestError):
    """HTTP 400 invalid, corrupt, or oversized-dimension uploaded image."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail=detail, title="Invalid Image")


class ForbiddenError(AppError):
    """HTTP 403 ownership or authorization failure."""

    def __init__(self, detail: str = "You are not authorized for this action.") -> None:
        super().__init__(
            status_code=403,
            title="Forbidden",
            detail=detail,
            error_type="https://httpstatuses.io/403",
        )


class NotFoundError(AppError):
    """HTTP 404 missing resource error."""

    def __init__(self, detail: str = "Requested resource was not found.") -> None:
        super().__init__(
            status_code=404,
            title="Not Found",
            detail=detail,
            error_type="https://httpstatuses.io/404",
        )


class InvalidTransitionError(AppError):
    """HTTP 409 invalid state machine transition."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=409,
            title="Invalid State Transition",
            detail=detail,
            error_type="https://httpstatuses.io/409",
        )


class ConflictError(AppError):
    """HTTP 409 conflict with current resource state."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=409,
            title="Conflict",
            detail=detail,
            error_type="https://httpstatuses.io/409",
        )


class GoneError(AppError):
    """HTTP 410 expired resource error."""

    def __init__(self, detail: str = "This resource has expired.") -> None:
        super().__init__(
            status_code=410,
            title="Gone",
            detail=detail,
            error_type="https://httpstatuses.io/410",
        )


class PayloadTooLargeError(AppError):
    """HTTP 413 oversized payload error."""

    def __init__(self, detail: str = "Uploaded file exceeds maximum allowed size.") -> None:
        super().__init__(
            status_code=413,
            title="Payload Too Large",
            detail=detail,
            error_type="https://httpstatuses.io/413",
        )


class LockedError(AppError):
    """HTTP 423 resource locked after too many failed attempts."""

    def __init__(self, detail: str = "Resource is locked due to too many failed attempts.") -> None:
        super().__init__(
            status_code=423,
            title="Locked",
            detail=detail,
            error_type="https://httpstatuses.io/423",
        )


class RateLimitExceededError(AppError):
    """HTTP 429 rate limit exceeded error with Retry-After header."""

    def __init__(self, retry_after: int = 60) -> None:
        super().__init__(
            status_code=429,
            title="Too Many Requests",
            detail="Rate limit exceeded. Please wait before trying again.",
            error_type="https://httpstatuses.io/429",
            headers={"Retry-After": str(max(1, retry_after))},
        )


class ServiceUnavailableError(AppError):
    """HTTP 503 readiness or upstream failure."""

    def __init__(self, detail: str = "Service dependencies are unavailable.") -> None:
        super().__init__(
            status_code=503,
            title="Service Unavailable",
            detail=detail,
            error_type="https://httpstatuses.io/503",
        )


def build_problem_response(
    *,
    status_code: int,
    title: str,
    detail: str,
    error_type: str = "about:blank",
    field_errors: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build an RFC 7807 application/problem+json response."""
    body: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "request_id": request_id_var.get(),
        "field_errors": field_errors or [],
    }
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type=_PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach RFC 7807 exception handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return build_problem_response(
            status_code=exc.status_code,
            title=exc.title,
            detail=exc.detail,
            error_type=exc.error_type,
            field_errors=exc.field_errors,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        field_errors: list[dict[str, str]] = []
        for err in exc.errors():
            loc_parts = [str(part) for part in err.get("loc", ()) if part != "body"]
            field_name = ".".join(loc_parts) if loc_parts else "request"
            field_errors.append(
                {
                    "field": field_name,
                    "message": str(err.get("msg", "Invalid value")),
                }
            )
        return build_problem_response(
            status_code=422,
            title="Validation Error",
            detail="One or more request fields failed validation.",
            error_type="https://httpstatuses.io/422",
            field_errors=field_errors,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return build_problem_response(
            status_code=exc.status_code,
            title="HTTP Error",
            detail=str(exc.detail) if exc.detail else "Request failed.",
            error_type=f"https://httpstatuses.io/{exc.status_code}",
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error", extra={"error_class": type(exc).__name__})
        return build_problem_response(
            status_code=500,
            title="Internal Server Error",
            detail="An unexpected internal error occurred.",
            error_type="https://httpstatuses.io/500",
        )
