"""Standard error format (agreement section 8.1) and correlation id handling."""
import http
import re
import uuid
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from contracts.models import ErrorBody, ErrorCode, ErrorResponse

CORRELATION_HEADER = "X-Correlation-ID"
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,200}$")


def new_correlation_id() -> str:
    return "corr-" + uuid.uuid4().hex[:12]


def clean_correlation_id(value: Optional[str]) -> str:
    """Accept a client id only if it is harmless (no log injection); else make one."""
    return value if value and _SAFE_ID.match(value) else new_correlation_id()


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        details: Optional[dict[str, Any]] = None,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        self.retryable = retryable


def error_response(status: int, correlation_id: str, code: ErrorCode, message: str,
                   details: Optional[dict[str, Any]] = None, retryable: bool = False) -> JSONResponse:
    body = ErrorResponse(
        correlation_id=correlation_id,
        error=ErrorBody(code=code, message=message, details=details or {}, retryable=retryable),
    )
    return JSONResponse(
        status_code=status,
        content=body.model_dump(mode="json", exclude_none=True),
        headers={CORRELATION_HEADER: correlation_id},
    )


def _cid(request: Request) -> str:
    return getattr(request.state, "correlation_id", None) or new_correlation_id()


_STATUS_TO_CODE = {
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.RATE_LIMITED,
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return error_response(exc.status_code, _cid(request), exc.code, exc.message,
                              exc.details, exc.retryable)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        # Never echo the rejected input back: only location, message and type.
        problems = [
            {"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return error_response(422, _cid(request), ErrorCode.VALIDATION_ERROR,
                              "Request validation failed", {"errors": problems})

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        code = _STATUS_TO_CODE.get(
            exc.status_code,
            ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.VALIDATION_ERROR,
        )
        return error_response(exc.status_code, _cid(request), code,
                              http.HTTPStatus(exc.status_code).phrase)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # Details stay in server logs (Student 1 adds structured logging); never in the response.
        return error_response(500, _cid(request), ErrorCode.INTERNAL_ERROR,
                              "Internal server error", retryable=True)
