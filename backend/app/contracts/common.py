"""Shared v1 wire types. Authentication and ownership checks belong to access."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)

MAX_JSON_BYTES = 64 * 1024
ERROR_STATUSES = (401, 403, 404, 409, 413, 422, 429, 500, 503)


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


T = TypeVar("T")


def _true(value: object) -> Literal[True]:
    if value is not True:
        raise ValueError("explicit true required")
    return True


ExplicitTrue = Annotated[Literal[True], BeforeValidator(_true)]


# JSON arrays decode to lists. Coerce only the outer collection so item types
# stay strict and Pydantic applies length constraints to the array schema.
Array = Annotated[tuple[T, ...], Field(strict=False)]
Text = Annotated[str, Field(pattern=r"\S")]
Question = Annotated[Text, Field(max_length=4000)]
Id = Annotated[str, Field(pattern=r"^[^\s\x00-\x1f\x7f]+$")]
Positive = Annotated[int, Field(gt=0, le=2**63 - 1)]
Count = Annotated[int, Field(ge=0)]
Segment = Literal["intraday", "delivery"]
Workflow = Literal["F01", "F02", "F03", "F04", "F05"]
Scope = Literal[
    "portfolio:read",
    "rules:write",
    "paper:preview",
    "paper:confirm",
    "paper:advance",
    "investigations:run",
    "investigations:read",
    "diagnostics:read",
]

# Preserve the original representation. Decimal conversion is local to validation.
Money = Annotated[str, Field(pattern=r"^-?[0-9]{1,14}(\.[0-9]{1,6})?$")]


def _positive(value: str) -> str:
    if Decimal(value) <= 0:
        raise ValueError("positive amount required")
    return value


Price = Annotated[Money, AfterValidator(_positive)]


def _day(value: str) -> str:
    date.fromisoformat(value)
    return value


Day = Annotated[
    str,
    Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", json_schema_extra={"format": "date"}),
    AfterValidator(_day),
]


def _instant(value: str) -> str:
    datetime.fromisoformat(value)
    return value


Instant = Annotated[
    str,
    Field(
        pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$",
        json_schema_extra={"format": "date-time"},
    ),
    AfterValidator(_instant),
]


class DateRange(Wire):
    from_date: Day | None = None
    to_date: Day | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("reversed date range")
        return self


class Health(Wire):
    status: Literal["ready"]


class Login(Wire):
    login: Text
    password: SecretStr = Field(min_length=1, repr=False)


class Token(Wire):
    access_token: Id = Field(repr=False)
    token_type: Literal["Bearer"]
    expires_in: Positive


class AuthHeaders(Wire):
    """Only the projected credential headers. The transport rejects duplicates."""

    authorization: SecretStr | None = Field(default=None, alias="Authorization", repr=False)
    api_key: SecretStr | None = Field(default=None, alias="X-API-Key", repr=False)

    @model_validator(mode="after")
    def one_credential(self) -> Self:
        if (self.authorization is None) == (self.api_key is None):
            raise ValueError("exactly one credential required")
        if self.authorization is not None:
            scheme, _, token = self.authorization.get_secret_value().partition(" ")
            if scheme.lower() != "bearer":
                raise ValueError("bearer required")
        elif self.api_key is not None:
            token = self.api_key.get_secret_value()
        else:
            raise ValueError("credential required")
        if not token.isascii() or not token.isprintable() or not token or " " in token:
            raise ValueError("invalid credential format")
        return self


class WriteHeaders(AuthHeaders):
    key: Annotated[str, Field(pattern=r"^[!-~]{16,128}$", alias="Idempotency-Key", repr=False)]


class StreamHeaders(AuthHeaders):
    accept: Literal["text/event-stream"] = Field(alias="Accept")
    last_event_id: Annotated[str, Field(pattern=r"^[0-9]+$")] | None = Field(
        default=None, alias="Last-Event-ID"
    )


class ResponseHeaders(Wire):
    request_id: Id = Field(alias="X-Request-ID")


class PrivateHeaders(ResponseHeaders):
    cache_control: Literal["no-store"] = Field(alias="Cache-Control")


class ThrottleHeaders(ResponseHeaders):
    retry_after: Annotated[str, Field(pattern=r"^[0-9]+$", alias="Retry-After")]


class Error(Wire):
    code: Id
    message: Text
    retryable: bool
    trace_id: Id
