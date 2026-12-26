"""Typed tables. Alembic owns the DDL. tests/db compares both in PostgreSQL."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    Dialect,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    TypeDecorator,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.contracts.common import Scope, Segment, Workflow
from app.contracts.events import ToolData
from app.contracts.investigations import Clarification

Mode = Literal["offline_replay", "connected_evaluation"]
Status = Literal[
    "queued", "running", "needs_clarification", "completed", "partial", "failed", "cancelled"
]
# What the contract's \s matches beyond ASCII. PostgreSQL's own \s depends on the locale.
UNICODE_SPACE = r"\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
TERMINAL = "('completed', 'partial', 'failed', 'cancelled')"


class Money(TypeDecorator[Decimal]):
    """Reject what NUMERIC(20,6) would silently round or accept as NaN."""

    impl = Numeric(20, 6)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Decimal | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, Decimal | int):
            raise TypeError("money requires Decimal")
        amount = Decimal(value)
        exponent = amount.as_tuple().exponent
        if not isinstance(exponent, int):
            raise ValueError("money must be finite")
        if exponent < -6:
            raise ValueError("money allows at most six fractional digits")
        return amount


Id = Annotated[str, mapped_column(Text, primary_key=True)]
Amount = Annotated[Decimal, mapped_column(Money)]
Time = Annotated[datetime, mapped_column(DateTime(timezone=True))]
Qty = Annotated[int, mapped_column(BigInteger)]
# A Python None is SQL NULL, never a JSON null that would satisfy NOT NULL.
Json = Annotated[dict[str, Any], mapped_column(JSONB(none_as_null=True))]
Texts = Annotated[list[str], mapped_column(ARRAY(Text))]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map = {str: Text}

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=100
    )


def _check(name: str, sql: str) -> CheckConstraint:
    return CheckConstraint(sql, name=name)


def _enum(column: str, literal: Any) -> CheckConstraint:
    return _check(column, f"{column} IN {_values(literal)}")


def _values(literal: Any) -> str:
    return "(" + ", ".join(f"'{value}'" for value in get_args(literal)) + ")"


def _subset(column: str, literal: Any) -> str:
    return f"{column} <@ ARRAY[{_values(literal)[1:-1]}]::text[]"


def _positive(*columns: str) -> list[CheckConstraint]:
    return [_check(column, f"{column} > 0") for column in columns]


def _price(column: str) -> CheckConstraint:
    # NaN sorts above Infinity in PostgreSQL, so the upper bound rejects both.
    return _check(column, f"{column} > 0 AND {column} < 'Infinity'::numeric")


def _cash(column: str) -> CheckConstraint:
    return _check(column, f"{column} >= 0 AND {column} < 'Infinity'::numeric")


def _object(column: str) -> CheckConstraint:
    return _check(column, f"jsonb_typeof({column}) = 'object'")


def _ref(table: str, *columns: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(columns, [f"{table}.{c}" for c in columns], ondelete="RESTRICT")


def _owned(parent: str, key: str) -> ForeignKeyConstraint:
    """The row and the parent it names must belong to the same account."""
    return _ref(parent, "account_id", key)


class Principal(Base):
    __tablename__ = "principals"
    principal_id: Mapped[Id]
    login: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool]
    token_version: Mapped[Qty]
    __table_args__ = (
        UniqueConstraint("login"),
        _check("login", "login <> '' AND login = lower(btrim(login))"),
        _check("password_hash", "starts_with(password_hash, '$argon2id$')"),
        _enum("role", Literal["learner", "reviewer"]),
        *_positive("token_version"),
    )


class ApiKey(Base):
    __tablename__ = "api_keys"
    key_id: Mapped[Id]
    principal_id: Mapped[str]
    digest: Mapped[str]
    scopes: Mapped[Texts]
    expires_at: Mapped[Time | None]
    revoked_at: Mapped[Time | None]
    __table_args__ = (
        _ref("principals", "principal_id"),
        UniqueConstraint("digest"),
        _check("scopes", f"cardinality(scopes) > 0 AND {_subset('scopes', Scope)}"),
        Index("ix_api_keys_principal", "principal_id"),
    )


class Dataset(Base):
    __tablename__ = "datasets"
    dataset_id: Mapped[Id]
    name: Mapped[str]
    version: Mapped[str]
    provenance: Mapped[str]
    content_hash: Mapped[str]
    __table_args__ = (
        UniqueConstraint("name", "version"),
        _enum("provenance", Literal["synthetic", "permitted"]),
    )


class Account(Base):
    __tablename__ = "accounts"
    account_id: Mapped[Id]
    principal_id: Mapped[str]
    dataset_id: Mapped[str]
    opening_cash: Mapped[Amount]
    cash: Mapped[Amount]
    replay_at: Mapped[Time]
    revision: Mapped[Qty]
    __table_args__ = (
        _ref("principals", "principal_id"),
        _ref("datasets", "dataset_id"),
        UniqueConstraint("principal_id"),
        UniqueConstraint("principal_id", "account_id"),
        _cash("opening_cash"),
        _cash("cash"),
        *_positive("revision"),
    )


class MarketSession(Base):
    __tablename__ = "sessions"
    dataset_id: Mapped[Id]
    session_date: Mapped[date] = mapped_column(primary_key=True)
    opens_at: Mapped[Time]
    closes_at: Mapped[Time]
    __table_args__ = (
        _ref("datasets", "dataset_id"),
        _check("hours", "opens_at < closes_at"),
        _check(
            "session_date",
            "session_date = (opens_at AT TIME ZONE 'Asia/Kolkata')::date"
            " AND session_date = (closes_at AT TIME ZONE 'Asia/Kolkata')::date",
        ),
    )


class Instrument(Base):
    __tablename__ = "instruments"
    instrument_id: Mapped[Id]
    exchange: Mapped[str]
    symbol: Mapped[str]
    isin: Mapped[str | None]
    currency: Mapped[str]
    __table_args__ = (
        UniqueConstraint("exchange", "symbol"),
        _enum("exchange", Literal["NSE"]),
        _enum("currency", Literal["INR"]),
    )


class Observation(Base):
    __tablename__ = "observations"
    observation_id: Mapped[Id]
    dataset_id: Mapped[str]
    instrument_id: Mapped[str]
    provider: Mapped[str]
    mode: Mapped[str]
    kind: Mapped[str]
    interval_code: Mapped[str]
    basis: Mapped[str]
    observed_at: Mapped[Time]
    available_at: Mapped[Time]
    source_revision: Mapped[str]
    data: Mapped[Json]
    __table_args__ = (
        _ref("datasets", "dataset_id"),
        _ref("instruments", "instrument_id"),
        UniqueConstraint(
            "dataset_id",
            "instrument_id",
            "provider",
            "mode",
            "kind",
            "interval_code",
            "basis",
            "observed_at",
            "source_revision",
            name="uq_observations_revision",
        ),
        _enum("mode", Mode),
        _enum("kind", Literal["bar", "quote", "action"]),
        _check("interval_code", "(kind = 'bar') = (interval_code <> 'event')"),
        # Corporate actions can be announced before their effective time.
        _check("available_at", "kind = 'action' OR available_at >= observed_at"),
        # coalesce turns a missing key into a rejection. Bad numbers fail their cast.
        _check(
            "data",
            "jsonb_typeof(data) = 'object' AND coalesce(CASE kind"
            " WHEN 'bar' THEN (data->>'low')::numeric > 0"
            " AND (data->>'low')::numeric <="
            " least((data->>'open')::numeric, (data->>'close')::numeric)"
            " AND (data->>'high')::numeric >="
            " greatest((data->>'open')::numeric, (data->>'close')::numeric)"
            " AND (data->>'high')::numeric < 'Infinity'::numeric"
            " AND (data->>'open') IS NOT NULL AND (data->>'close') IS NOT NULL"
            " AND (data->>'volume')::bigint >= 0"
            " WHEN 'quote' THEN (data->>'price')::numeric > 0"
            " AND (data->>'price')::numeric < 'Infinity'::numeric"
            " ELSE (data->>'type') IS NOT NULL AND (data->>'ex_date') IS NOT NULL END, false)",
        ),
        Index(
            "ix_observations_as_of",
            "dataset_id",
            "instrument_id",
            "provider",
            "mode",
            "kind",
            "interval_code",
            "basis",
            text("observed_at DESC"),
            text("available_at DESC"),
        ),
    )


class RuleVersion(Base):
    __tablename__ = "rule_versions"
    rule_id: Mapped[Id]
    account_id: Mapped[str]
    version: Mapped[Qty]
    effective_at: Mapped[Time]
    config: Mapped[Json]
    __table_args__ = (
        _ref("accounts", "account_id"),
        UniqueConstraint("account_id", "rule_id"),
        UniqueConstraint("account_id", "version"),
        UniqueConstraint("account_id", "effective_at"),
        *_positive("version"),
        _object("config"),
        Index("ix_rules_as_of", "account_id", text("effective_at DESC")),
    )


class Position(Base):
    __tablename__ = "positions"
    trade_id: Mapped[Id]
    account_id: Mapped[str]
    instrument_id: Mapped[str]
    segment: Mapped[str]
    state: Mapped[str]
    original_qty: Mapped[Qty]
    open_qty: Mapped[Qty]
    opened_at: Mapped[Time]
    closed_at: Mapped[Time | None]
    origin: Mapped[str]
    __table_args__ = (
        _ref("accounts", "account_id"),
        _ref("instruments", "instrument_id"),
        UniqueConstraint("account_id", "trade_id"),
        _enum("segment", Segment),
        _enum("state", Literal["open", "unresolved", "closed"]),
        _enum("origin", Literal["historical", "simulated", "recorded_replay"]),
        *_positive("original_qty"),
        _check("open_qty", "open_qty >= 0 AND open_qty <= original_qty"),
        _check(
            "closed",
            "(state = 'closed') = (open_qty = 0) AND (state = 'closed') = (closed_at IS NOT NULL)",
        ),
        _check("closed_at", "closed_at >= opened_at"),
        Index(
            "uq_positions_active",
            "account_id",
            "instrument_id",
            "segment",
            unique=True,
            postgresql_where=text("state IN ('open', 'unresolved')"),
        ),
        Index("ix_positions_page", "account_id", text("opened_at DESC"), text("trade_id DESC")),
    )


class PlanSnapshot(Base):
    __tablename__ = "plan_snapshots"
    plan_id: Mapped[Id]
    account_id: Mapped[str]
    trade_id: Mapped[str]
    rule_id: Mapped[str]
    decision_at: Mapped[Time]
    stop: Mapped[Amount | None]
    inputs: Mapped[Json]
    __table_args__ = (
        _owned("positions", "trade_id"),
        _owned("rule_versions", "rule_id"),
        UniqueConstraint("trade_id"),
        _price("stop"),
        _object("inputs"),
    )


class Preview(Base):
    __tablename__ = "previews"
    preview_id: Mapped[Id]
    account_id: Mapped[str]
    principal_id: Mapped[str]
    instrument_id: Mapped[str]
    trade_id: Mapped[str | None]
    side: Mapped[str]
    segment: Mapped[str]
    quantity: Mapped[Qty]
    stop: Mapped[Amount | None]
    rule_id: Mapped[str]
    quote_id: Mapped[str] = mapped_column(
        ForeignKey("observations.observation_id", ondelete="RESTRICT")
    )
    price: Mapped[Amount]
    replay_at: Mapped[Time]
    account_revision: Mapped[Qty]
    expires_at: Mapped[Time]
    consumed_at: Mapped[Time | None]
    __table_args__ = (
        _ref("accounts", "principal_id", "account_id"),
        _ref("instruments", "instrument_id"),
        _owned("positions", "trade_id"),
        _owned("rule_versions", "rule_id"),
        UniqueConstraint("account_id", "preview_id"),
        _enum("side", Literal["buy", "sell"]),
        _enum("segment", Segment),
        *_positive("quantity", "account_revision"),
        _price("stop"),
        _price("price"),
        # Only executable previews are stored: a stop below entry, or an exit of a known trade.
        _check(
            "side_fields",
            "CASE side WHEN 'buy' THEN trade_id IS NULL AND stop IS NOT NULL AND stop < price"
            " ELSE trade_id IS NOT NULL AND stop IS NULL END",
        ),
        Index("ix_previews_expiry", "account_id", "expires_at"),
    )


class PaperOrder(Base):
    __tablename__ = "paper_orders"
    order_id: Mapped[Id]
    account_id: Mapped[str]
    trade_id: Mapped[str]
    preview_id: Mapped[str | None]
    side: Mapped[str]
    quantity: Mapped[Qty]
    origin: Mapped[str]
    executed_at: Mapped[Time]
    auto_close_key: Mapped[str | None]
    __table_args__ = (
        _owned("positions", "trade_id"),
        _owned("previews", "preview_id"),
        UniqueConstraint("account_id", "order_id"),
        UniqueConstraint("preview_id"),
        UniqueConstraint("auto_close_key"),
        _enum("side", Literal["buy", "sell"]),
        _enum("origin", Literal["user", "seed", "session_close"]),
        *_positive("quantity"),
        _check("preview_id", "(origin = 'user') = (preview_id IS NOT NULL)"),
        _check(
            "auto_close_key",
            "(origin = 'session_close') = (auto_close_key IS NOT NULL)"
            " AND (origin <> 'session_close' OR side = 'sell')",
        ),
        Index("ix_paper_orders_trade", "account_id", "trade_id"),
    )


class Fill(Base):
    __tablename__ = "fills"
    fill_id: Mapped[Id]
    account_id: Mapped[str]
    order_id: Mapped[str]
    provider: Mapped[str]
    execution_id: Mapped[str]
    quantity: Mapped[Qty]
    price: Mapped[Amount]
    executed_at: Mapped[Time]
    __table_args__ = (
        _owned("paper_orders", "order_id"),
        UniqueConstraint("account_id", "fill_id"),
        UniqueConstraint("account_id", "provider", "execution_id"),
        *_positive("quantity"),
        _price("price"),
        Index("ix_fills_order", "order_id", "executed_at", "fill_id"),
    )


class LedgerEntry(Base):
    __tablename__ = "ledger"
    entry_id: Mapped[Id]
    account_id: Mapped[str]
    fill_id: Mapped[str]
    cash_delta: Mapped[Amount]
    posted_at: Mapped[Time]
    __table_args__ = (
        _owned("fills", "fill_id"),
        UniqueConstraint("fill_id"),
        _check("cash_delta", "cash_delta <> 0 AND cash_delta < 'Infinity'::numeric"),
        Index("ix_ledger_account", "account_id", "posted_at", "entry_id"),
    )


class CommandReceipt(Base):
    """A deferred trigger rejects a reservation still incomplete at commit."""

    __tablename__ = "command_receipts"
    principal_id: Mapped[Id]
    operation: Mapped[Id]
    idempotency_key: Mapped[Id]
    account_id: Mapped[str]
    request_hash: Mapped[str]
    order_id: Mapped[str | None]
    status_code: Mapped[int | None] = mapped_column(SmallInteger)
    response: Mapped[Json | None]
    committed_at: Mapped[Time | None]
    __table_args__ = (
        _ref("accounts", "principal_id", "account_id"),
        _owned("paper_orders", "order_id"),
        UniqueConstraint("order_id"),
        _enum("operation", Literal["paper:confirm", "paper:advance"]),
        _check("status_code", "status_code >= 200 AND status_code < 300"),
        _object("response"),
        _check("result", "num_nulls(status_code, response, committed_at) IN (0, 3)"),
        _check(
            "order_id",
            "CASE operation WHEN 'paper:confirm' THEN (order_id IS NULL) = (committed_at IS NULL)"
            " ELSE order_id IS NULL END",
        ),
    )


class Thread(Base):
    __tablename__ = "threads"
    thread_id: Mapped[Id]
    account_id: Mapped[str]
    updated_at: Mapped[Time]
    __table_args__ = (
        _ref("accounts", "account_id"),
        UniqueConstraint("account_id", "thread_id"),
        Index("ix_threads_account", "account_id", "updated_at"),
    )


class Investigation(Base):
    __tablename__ = "investigations"
    investigation_id: Mapped[Id]
    account_id: Mapped[str]
    thread_id: Mapped[str]
    trace_id: Mapped[str]
    mode: Mapped[str]
    dataset_id: Mapped[str]
    as_of: Mapped[Time]
    status: Mapped[str]
    revision: Mapped[Qty]
    request: Mapped[Json]
    workflows: Mapped[Texts]
    versions: Mapped[Json]
    remaining_models: Mapped[int] = mapped_column(Integer)
    remaining_tools: Mapped[int] = mapped_column(Integer)
    clarifications: Mapped[int] = mapped_column(Integer)
    pending_field: Mapped[str | None]
    deadline_at: Mapped[Time | None]
    lease_owner: Mapped[str | None]
    lease_epoch: Mapped[Qty]
    lease_until: Mapped[Time | None]
    last_seq: Mapped[Qty]
    finished_at: Mapped[Time | None]
    # Written with status and finished_at in one UPDATE. Fixed safe messages only.
    error: Mapped[Json | None]
    __table_args__ = (
        _owned("threads", "thread_id"),
        _ref("datasets", "dataset_id"),
        UniqueConstraint("account_id", "investigation_id"),
        UniqueConstraint("trace_id"),
        _enum("mode", Mode),
        _enum("status", Status),
        *_positive("revision"),
        _object("request"),
        _object("versions"),
        _check("workflows", f"cardinality(workflows) <= 5 AND {_subset('workflows', Workflow)}"),
        _check("remaining_models", "remaining_models BETWEEN 0 AND 3"),
        _check("remaining_tools", "remaining_tools BETWEEN 0 AND 8"),
        _check("clarifications", "clarifications BETWEEN 0 AND 2"),
        _enum("pending_field", Clarification.model_fields["field"].annotation),
        _check("pause", "(status = 'needs_clarification') = (pending_field IS NOT NULL)"),
        _check(
            "lease",
            "(lease_owner IS NULL) = (lease_until IS NULL)"
            " AND (status <> 'running' OR lease_owner IS NOT NULL)"
            " AND (status <> 'needs_clarification'"
            " OR (lease_owner IS NULL AND deadline_at IS NULL))",
        ),
        _check("lease_epoch", "lease_epoch >= 0"),
        _check("last_seq", "last_seq >= 0"),
        _check("finished_at", f"(status IN {TERMINAL}) = (finished_at IS NOT NULL)"),
        _check(
            "error",
            "CASE WHEN status <> 'failed' THEN error IS NULL"
            " WHEN jsonb_typeof(error) = 'object' THEN coalesce("
            "error - ARRAY['code', 'message', 'retryable'] = '{}'::jsonb"
            " AND jsonb_typeof(error -> 'code') = 'string'"
            " AND jsonb_typeof(error -> 'message') = 'string'"
            " AND jsonb_typeof(error -> 'retryable') = 'boolean'"
            rf" AND (error ->> 'code') ~ '^[^\u0001-\u0020\u007f{UNICODE_SPACE}]{{1,64}}$'"
            rf" AND (error ->> 'message') ~ '[^\u0009-\u000d\u0020{UNICODE_SPACE}]'"
            " AND char_length(error ->> 'message') <= 500, false)"
            " ELSE false END",
        ),
        Index(
            "ix_investigations_queued",
            "status",
            "created_at",
            postgresql_where=text("status = 'queued'"),
        ),
        Index(
            "ix_investigations_lease",
            "lease_until",
            postgresql_where=text("status = 'running'"),
        ),
        Index("ix_investigations_history", "account_id", text("created_at DESC")),
        Index("ix_investigations_thread", "account_id", "thread_id"),
    )


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"
    investigation_id: Mapped[Id]
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    account_id: Mapped[str]
    kind: Mapped[str]
    payload: Mapped[Json]
    __table_args__ = (
        _owned("investigations", "investigation_id"),
        *_positive("seq"),
        _enum(
            "kind",
            Literal[
                "queued",
                "workflow_started",
                "tool_completed",
                "finding",
                "needs_clarification",
                "terminal",
            ],
        ),
        _object("payload"),
        Index(
            "uq_investigation_events_terminal",
            "investigation_id",
            unique=True,
            postgresql_where=text("kind = 'terminal'"),
        ),
    )


class Report(Base):
    __tablename__ = "reports"
    investigation_id: Mapped[Id]
    account_id: Mapped[str]
    schema_version: Mapped[str]
    body: Mapped[Json]
    mode: Mapped[str]
    __table_args__ = (
        _owned("investigations", "investigation_id"),
        _object("body"),
        _enum("mode", Mode),
    )


class Evidence(Base):
    __tablename__ = "evidence"
    investigation_id: Mapped[Id]
    evidence_id: Mapped[Id]
    account_id: Mapped[str]
    observation_id: Mapped[str | None]
    ref: Mapped[str]
    source_at: Mapped[Time]
    available_at: Mapped[Time]
    purpose: Mapped[str]
    snapshot: Mapped[Json | None]
    __table_args__ = (
        _owned("investigations", "investigation_id"),
        _ref("observations", "observation_id"),
        _enum("purpose", Literal["decision", "outcome"]),
        _object("snapshot"),
        Index("ix_evidence_observation", "observation_id"),
    )


class ToolRun(Base):
    __tablename__ = "tool_runs"
    run_id: Mapped[Id]
    account_id: Mapped[str]
    investigation_id: Mapped[str]
    logical_call_id: Mapped[str]
    attempt: Mapped[int] = mapped_column(Integer)
    # Not an enum: a denied call must still be recorded when its alias is not in the registry.
    alias: Mapped[str]
    outcome: Mapped[str]
    elapsed_ms: Mapped[int] = mapped_column(Integer)
    reason_code: Mapped[str | None]
    __table_args__ = (
        _owned("investigations", "investigation_id"),
        UniqueConstraint("investigation_id", "logical_call_id", "attempt"),
        *_positive("attempt"),
        _enum("outcome", ToolData.model_fields["outcome"].annotation),
        _check("elapsed_ms", "elapsed_ms >= 0"),
    )
