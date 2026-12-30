"""Shared v1 wire types. Authentication and ownership checks belong to access."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from typing import Annotated, Any, Literal, Self, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    RootModel,
    SecretStr,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema
from pydantic_core import CoreSchema, core_schema

MAX_JSON_BYTES = 64 * 1024
# The largest integer a JavaScript client can read exactly.
MAX_SAFE_INTEGER = 2**53 - 1
# Response bounds. They protect clients and must never truncate a result. A producer that
# would exceed one reports failed work instead of dropping rows.
# Records are cited sources, fills or positions. An investigation makes at most 8 logical
# calls of at most 1,000 rows (TOOL_PERMISSIONS section 3), so it cannot cite more than 8,000.
MAX_RECORDS = 10_000
# Lines are findings, limitations, failed work or sessions. The largest F02 report has 100
# trades with three rules and a lookup each. F03 adds at most one line per session with entries.
MAX_LINES = 2_000
# Session dates use Asia/Kolkata, which has no daylight saving.
IST = timezone(timedelta(hours=5, minutes=30))
# Every instant in this range converts to UTC and to IST between years 1 and 9999, which is all
# that Python can hold. PostgreSQL stores more than its driver can read back.
EARLIEST = datetime(1, 1, 1, tzinfo=UTC)
LATEST = datetime(9999, 12, 31, 23, 59, 59, 999999, tzinfo=IST)
# NUMERIC(20,6)
MAX_MONEY = Decimal("99999999999999.999999")
ERROR_STATUSES = (401, 403, 404, 409, 413, 422, 429, 500, 503)


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


T = TypeVar("T")


class RootWire[Root](RootModel[Root]):
    """A union command or response. Validation errors hide the input, as in Wire."""

    model_config = ConfigDict(hide_input_in_errors=True)


@dataclass(frozen=True, slots=True)
class Tagged:
    """Choose a union member by one field, without repeating a refused tag.

    Pydantic's own message quotes the tag, even when the input is hidden.
    """

    field: str

    def __get_pydantic_core_schema__(
        self, source: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        schema = handler(Annotated[source, Field(discriminator=self.field)])
        if schema["type"] != "tagged-union":
            raise TypeError("a tagged union is required")
        return {
            **schema,
            "custom_error_type": "invalid_tag",
            "custom_error_message": f"{self.field} is missing or not supported",
        }


def _true(value: object) -> Literal[True]:
    if value is not True:
        raise ValueError("explicit true required")
    return True


ExplicitTrue = Annotated[Literal[True], BeforeValidator(_true)]


@dataclass(frozen=True, slots=True)
class Matches:
    """One pattern for both the validator and the schema.

    Pydantic's default regex engine has no lookahead, and JSON Schema clients do.
    """

    pattern: str

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return core_schema.no_info_after_validator_function(self._check, handler(source))

    def _check(self, value: str) -> str:
        if not re.fullmatch(self.pattern, value):
            raise ValueError("unsupported amount")
        return value

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {**handler(schema), "pattern": self.pattern}


class Unique:
    """Reject repeated items and publish uniqueItems."""

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return core_schema.no_info_after_validator_function(self._check, handler(source))

    @staticmethod
    def _check(value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("duplicate item")
        return value

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {**handler(schema), "uniqueItems": True}


def _not_null(value: object) -> object:
    if value is None:
        raise ValueError("omit an optional field instead of sending null")
    return value


def _is_none(value: object) -> bool:
    return value is None


def _drop_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)


# Null and absent are different on the wire. A required nullable field is known but its value
# is unavailable. An optional field uses Omit with a default of None: the wire omits it, never
# carries null, and the schema does not offer null.
Omit = Annotated[
    T | SkipJsonSchema[None],
    BeforeValidator(_not_null),
    Field(exclude_if=_is_none, json_schema_extra=_drop_default),
]


# JSON arrays decode to lists. Coerce only the outer collection so item types
# stay strict and Pydantic applies length constraints to the array schema.
Array = Annotated[tuple[T, ...], Field(strict=False)]
# PostgreSQL text cannot hold U+0000 or a lone surrogate. Pydantic strings already refuse the
# surrogate, so each text pattern only has to exclude U+0000. Start with \s* and not [^\x00]*,
# which gives a browser many ways to match the same text and takes quadratic time.
Text = Annotated[str, Field(pattern=r"^\s*[^\s\x00][^\x00]*$")]
Question = Annotated[Text, Field(max_length=4000)]
Id = Annotated[str, Field(pattern=r"^[^\s\x00-\x1f\x7f]+$")]
Positive = Annotated[int, Field(gt=0, le=MAX_SAFE_INTEGER)]
Count = Annotated[int, Field(ge=0, le=MAX_SAFE_INTEGER)]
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
NonNegativeMoney = Annotated[str, Field(pattern=r"^[0-9]{1,14}(\.[0-9]{1,6})?$")]
Price = Annotated[str, Matches(r"^(?=.*[1-9])[0-9]{1,14}(\.[0-9]{1,6})?$")]
# Above 0 and at most 100, with the same digits as Price.
Percentage = Annotated[
    str,
    Matches(
        r"^(?=.*[1-9])(0{0,11}100(\.0{1,6})?|0{0,12}[0-9]{1,2}(\.[0-9]{1,6})?)$",
    ),
]


def _day(value: str) -> str:
    date.fromisoformat(value)
    return value


Day = Annotated[
    str,
    Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", json_schema_extra={"format": "date"}),
    AfterValidator(_day),
]


def _instant(value: str) -> str:
    if not EARLIEST <= datetime.fromisoformat(value) <= LATEST:
        raise ValueError("instant outside the supported range")
    return value


Instant = Annotated[
    str,
    Field(
        pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]{1,6})?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$",
        json_schema_extra={"format": "date-time"},
    ),
    AfterValidator(_instant),
]


def session_date(instant: str) -> str:
    """The India calendar date of an Instant, in the same form as Day."""
    return datetime.fromisoformat(instant).astimezone(IST).date().isoformat()


def require_money(*lots: tuple[int, str]) -> None:
    """Reject a total of quantity times price that Money cannot hold.

    60 digits keep the sum exact for the largest array, whatever context the caller has set.
    """
    with localcontext(prec=60):
        if sum(quantity * Decimal(price) for quantity, price in lots) > MAX_MONEY:
            raise ValueError("amount exceeds the supported money range")


def require_price_range(low: str, high: str, *prices: str) -> None:
    if not all(Decimal(low) <= Decimal(price) <= Decimal(high) for price in prices):
        raise ValueError("open and close must lie within the candle range")


class DateRange(Wire):
    from_date: Omit[Day] = None
    to_date: Omit[Day] = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("reversed date range")
        return self


class ByWorkflow(Wire):
    """Optional entries keyed by workflow ID, with at least one present."""

    model_config = ConfigDict(json_schema_extra={"minProperties": 1})

    @model_validator(mode="after")
    def not_empty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one workflow entry required")
        return self


class Health(Wire):
    status: Literal["ready"]


def _password(value: SecretStr) -> SecretStr:
    # Unlike str, SecretStr accepts a lone surrogate.
    if re.search("[\x00\ud800-\udfff]", value.get_secret_value()):
        raise ValueError("unsupported character")
    return value


class Login(Wire):
    login: Text
    password: Annotated[SecretStr, AfterValidator(_password)] = Field(
        min_length=1, repr=False, json_schema_extra={"pattern": r"^[^\x00]+$"}
    )


class Token(Wire):
    access_token: Id = Field(repr=False)
    token_type: Literal["Bearer"]
    expires_in: Positive


class AuthHeaders(Wire):
    """Only the projected credential headers. The transport rejects duplicates."""

    authorization: Omit[SecretStr] = Field(default=None, alias="Authorization", repr=False)
    api_key: Omit[SecretStr] = Field(default=None, alias="X-API-Key", repr=False)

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
    last_event_id: Omit[Annotated[str, Field(pattern=r"^[0-9]{1,16}$")]] = Field(
        default=None, alias="Last-Event-ID"
    )


class ResponseHeaders(Wire):
    request_id: Id = Field(alias="X-Request-ID")


class PrivateHeaders(ResponseHeaders):
    cache_control: Literal["no-store"] = Field(alias="Cache-Control")


class ThrottleHeaders(ResponseHeaders):
    retry_after: Annotated[str, Field(pattern=r"^[0-9]+$", alias="Retry-After")]


# Only fixed request schema paths may cross the validation-error boundary.
# Unknown keys are reported against the enclosing field, never echoed. Header names are fixed too.
# Credential headers stay out because a bad credential is a 401 without details.
_REQUEST_FIELDS = frozenset(
    """
body login password as_of symbol segment from_date to_date cursor limit
expected_version effective_at config instrument_id side quantity stop trade_id preview_id
confirmed expected_revision to question workflows trade_ids thread_id inputs field value
config.max_risk config.max_projected_daily_loss config.max_entries config.max_exposure_pct
config.earliest_entry_ist config.require_above_sma20
inputs.F01 inputs.F01.benchmark inputs.F01.hypothetical
inputs.F02 inputs.F02.from_date inputs.F02.to_date inputs.F02.rule_id
inputs.F03 inputs.F03.from_date inputs.F03.to_date inputs.F03.segment
inputs.F04 inputs.F04.claim inputs.F04.claims inputs.F04.symbol
inputs.F05 inputs.F05.instrument_id inputs.F05.entry inputs.F05.quantity
inputs.F05.segment inputs.F05.stop
query symbol_prefix interval
Idempotency-Key Last-Event-ID
""".split()
)


class FieldIssue(Wire):
    """Only a schema path and a machine code. The access layer selects safe values."""

    path: Annotated[str, Field(json_schema_extra={"enum": sorted(_REQUEST_FIELDS)})]
    code: Literal[
        "required",
        "invalid",
        "invalid_type",
        "out_of_range",
        "invalid_format",
        "too_long",
        "duplicate",
        "conflict",
        "positive_integer",
        "unexpected_field",
    ]

    @model_validator(mode="after")
    def safe_path(self) -> Self:
        if self.path not in _REQUEST_FIELDS:
            raise ValueError("unrecognised schema path")
        return self


class Error(Wire):
    # The stored error has the same limits, counted in code points.
    code: Annotated[Id, Field(max_length=64)]
    message: Annotated[Text, Field(max_length=500)]
    retryable: bool
    trace_id: Id
    fields: Omit[Annotated[Array[FieldIssue], Field(min_length=1, max_length=32)]] = None

    @model_validator(mode="after")
    def validation_details_only(self) -> Self:
        if self.fields is not None and self.code != "VALIDATION_ERROR":
            raise ValueError("field details are reserved for validation errors")
        return self
