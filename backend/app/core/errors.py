"""One safe error envelope. Nothing here repeats a refused value or an exception text."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.contracts.common import _REQUEST_FIELDS, Error

Issue = tuple[str, str]  # path, code


class ApiError(Exception):
    status = 500
    code = "INTERNAL"
    message = "Something went wrong. Quote the trace ID when you report it."
    retryable = False

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        reason: str | None = None,
        retry_after: int | None = None,
        fields: Sequence[Issue] = (),
    ) -> None:
        """reason is a fixed word for the local log. The other values reach the client."""
        super().__init__()
        self.message = message or self.message
        self.code = code or self.code
        self.reason = reason
        self.retry_after = retry_after
        self.fields = fields


class Unauthenticated(ApiError):
    status, code = 401, "UNAUTHENTICATED"
    message = "Sign in again or check the credential."


class Forbidden(ApiError):
    """A missing scope and a missing account give the same answer. Only the log tells them apart."""

    status, code = 403, "FORBIDDEN"
    message = "This credential does not allow this request."


class NotFound(ApiError):
    """Absent, foreign and malformed IDs are the same to the caller."""

    status, code = 404, "NOT_FOUND"
    message = "Resource not found."


class Conflict(ApiError):
    """Always give the code that API_CONTRACTS names for the case."""

    status, code = 409, "CONFLICT"
    message = "The state changed. Refresh and try again."


class TooLarge(ApiError):
    status, code = 413, "TOO_LARGE"
    message = "The request body is larger than 64 KiB."


class Invalid(ApiError):
    status, code = 422, "VALIDATION_ERROR"
    message = "Check the indicated fields."


class RateLimited(ApiError):
    status, code = 429, "RATE_LIMITED"
    message = "Too many attempts. Wait before trying again."
    retryable = True


class Unavailable(ApiError):
    status, code = 503, "UNAVAILABLE"
    message = "A required service is not available. Try again later."
    retryable = True


def safe(error: Exception) -> ApiError:
    """The public answer for any exception."""
    if isinstance(error, ApiError):
        return error
    if isinstance(error, (OperationalError, InterfaceError, PoolTimeout, TimeoutError)):
        return Unavailable(reason="database" if not isinstance(error, TimeoutError) else "deadline")
    if isinstance(error, DBAPIError) and error.connection_invalidated:
        return Unavailable(reason="database")
    return ApiError(reason="unexpected")


def envelope(error: ApiError, trace_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "code": error.code,
        "message": error.message,
        "retryable": error.retryable,
        "trace_id": trace_id,
    }
    if error.fields:
        body["fields"] = [{"path": path, "code": code} for path, code in error.fields][:32]
    headers = {} if error.retry_after is None else {"Retry-After": str(max(1, error.retry_after))}
    return JSONResponse(Error.model_validate(body).model_dump(mode="json"), error.status, headers)


def describe(error: BaseException) -> dict[str, str]:
    """What a log may hold about an exception. Its text can quote user input or stored rows."""
    facts = {"error": type(error).__name__}
    original = getattr(error, "orig", None)
    if (state := getattr(original, "sqlstate", None)) is not None:
        facts["sqlstate"] = str(state)
        if constraint := getattr(getattr(original, "diag", None), "constraint_name", None):
            facts["constraint"] = str(constraint)
    trace = error.__traceback__
    while trace is not None:
        module = trace.tb_frame.f_globals.get("__name__", "")
        if module.startswith("app."):
            facts["at"] = f"{module}:{trace.tb_lineno}"
        trace = trace.tb_next
    return facts


_TIMES = {"as_of", "from_date", "to_date", "effective_at", "to", "config.earliest_entry_ist"}
_HEADERS = {"Idempotency-Key", "Last-Event-ID"}


def _path(place: Sequence[object]) -> str:
    """The deepest known field. Union tags and list positions are skipped."""
    path = ""
    for part in place[1:]:
        nested = f"{path}.{part}" if path else str(part)
        if nested in _REQUEST_FIELDS:
            path = nested
        elif part == "value":
            path = "value"  # In a clarification the union tag comes first and is a field name too.
    return path or str(place[0] if place else "body")


def _code(kind: str, path: str) -> str:
    fixed = {
        "missing": "required",
        "extra_forbidden": "unexpected_field",
        "json_invalid": "invalid_format",
        "greater_than": "positive_integer",  # Only whole numbers have this rule.
        "greater_than_equal": "out_of_range",
        "less_than_equal": "out_of_range",
        "out_of_range": "out_of_range",
        "conflict": "conflict",
        "string_too_long": "too_long",
        "too_long": "too_long",
    }
    if kind in fixed:
        return fixed[kind]
    if path in _TIMES or path in _HEADERS:
        return "invalid_format"
    return "invalid_type" if kind.endswith("_type") else "invalid"


def issues(errors: Iterable[Mapping[str, Any]]) -> list[Issue]:
    """Contract field paths and codes for Pydantic errors, each once and in order."""
    found: dict[Issue, None] = {}
    for error in errors:
        if error["type"] == "none_required":
            continue  # The other half of an optional field. The real problem is listed beside it.
        place = tuple(error["loc"])
        if error["type"] == "extra_forbidden":
            place = place[:-1]  # The last part is a name the caller chose.
        path = _path(place)
        kind = error["type"]
        # A reversed range is reported by the whole query, and contradictory fields by the body.
        if kind == "value_error" and path in ("query", "body"):
            path, kind = ("to_date" if path == "query" else path), "conflict"
        if path in _REQUEST_FIELDS:
            found[path, _code(kind, path)] = None
    return list(found)
