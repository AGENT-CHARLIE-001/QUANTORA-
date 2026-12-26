"""Every named CHECK, unique key, ownership key and final-row trigger rejects a bad write."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from psycopg import errors
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import (
    CheckConstraint,
    Connection,
    ForeignKeyConstraint,
    UniqueConstraint,
    text,
    update,
)
from sqlalchemy.exc import DBAPIError, IntegrityError, StatementError

from app.contracts.common import Error, Id, Text
from app.db.models import Money
from tests.db.world import (
    FAILED,
    LATER,
    ORDERED,
    TABLES,
    UNRECONCILED,
    Row,
    T,
    add,
    build,
    rows,
)

EARLIER = T - timedelta(minutes=1)
PAUSED = {
    "status": "needs_clarification",
    "lease_owner": None,
    "lease_until": None,
    "deadline_at": None,
}
BAR = {"kind": "bar", "interval_code": "1d"}


def bar(**changes: Any) -> Row:
    prices = {"open": "10", "high": "12", "low": "9", "close": "11", "volume": 0}
    return BAR | {"data": prices | changes}


ERROR: Row = FAILED["error"]
JSON_NULL = text("'null'::jsonb")


def with_each(key: str, values: list[Any]) -> list[Row]:
    return [ERROR | {key: value} for value in values]


BAD_ERRORS: list[Any] = [
    None,
    JSON_NULL,
    [],
    [ERROR],
    "SOURCE_UNAVAILABLE",
    1,
    True,
    {},
    *({key: ERROR[key] for key in ERROR if key != missing} for missing in ERROR),
    *(ERROR | {extra: "x"} for extra in ("trace_id", "stack", "provider", "fields")),
    *with_each("code", [None, 1, [], "", "A B", "A\n", "A\u00a0B", "A" * 65]),
    *with_each("message", [None, 1, {}, "", " \t\n", "\u00a0\u2003", "a" * 501]),
    *with_each("retryable", [None, "true", 1, 0, []]),
]
GOOD_ERRORS: list[Row] = [
    ERROR,
    ERROR | {"retryable": False},
    ERROR | {"code": "A", "message": "."},
    # Limits count code points, not bytes or UTF-16 units.
    ERROR | {"code": "\U0001f600" * 64, "message": "\U0001f600" * 500},
    ERROR | {"message": " two\nlines "},
]


def violated(error: pytest.ExceptionInfo[Any]) -> str | None:
    name = error.value.orig.diag.constraint_name
    assert name is None or isinstance(name, str)
    return name


CHECKS: list[tuple[str, str, Row]] = [
    ("principals", "login", {"login": "Learner"}),
    ("principals", "login", {"login": " learner"}),
    ("principals", "login", {"login": ""}),
    ("principals", "password_hash", {"password_hash": "plaintext"}),
    ("principals", "role", {"role": "admin"}),
    ("principals", "token_version", {"token_version": 0}),
    ("api_keys", "scopes", {"scopes": ["portfolio:read", "broker:trade"]}),
    ("api_keys", "scopes", {"scopes": []}),
    ("datasets", "provenance", {"provenance": "scraped"}),
    ("accounts", "opening_cash", {"opening_cash": Decimal("-0.000001")}),
    ("accounts", "cash", {"cash": Decimal("-0.000001")}),
    ("accounts", "revision", {"revision": 0}),
    ("sessions", "hours", {"closes_at": T}),
    ("sessions", "session_date", {"session_date": T.date() + timedelta(days=1)}),
    ("instruments", "exchange", {"exchange": "BSE"}),
    ("instruments", "currency", {"currency": "USD"}),
    ("observations", "mode", {"mode": "live"}),
    ("observations", "kind", {"kind": "news", "data": {"type": "x", "ex_date": "x"}}),
    ("observations", "interval_code", {"interval_code": "1d"}),
    ("observations", "interval_code", bar() | {"interval_code": "event"}),
    ("observations", "available_at", {"available_at": EARLIER}),
    ("observations", "data", {"data": {}}),
    ("observations", "data", {"data": []}),
    ("observations", "data", {"data": {"price": "NaN"}}),
    ("observations", "data", {"data": {"price": "0"}}),
    ("observations", "data", bar(open="13")),
    ("observations", "data", bar(close="8")),
    ("observations", "data", bar(high="10.5")),
    ("observations", "data", bar(low="0")),
    ("observations", "data", bar(high="Infinity")),
    ("observations", "data", bar(open=None)),
    ("observations", "data", bar(close=None)),
    ("observations", "data", bar(volume=-1)),
    ("observations", "data", bar(volume=None)),
    ("observations", "data", {"kind": "action", "data": {"type": "split"}}),
    ("rule_versions", "version", {"version": 0}),
    ("rule_versions", "config", {"config": []}),
    ("positions", "segment", {"segment": "margin"}),
    ("positions", "state", {"state": "pending"}),
    ("positions", "origin", {"origin": "broker"}),
    (
        "positions",
        "original_qty",
        {"original_qty": 0, "open_qty": 0, "state": "closed", "closed_at": T},
    ),
    ("positions", "open_qty", {"open_qty": 101}),
    ("positions", "open_qty", {"open_qty": -1}),
    ("positions", "closed", {"state": "closed"}),
    ("positions", "closed", {"state": "closed", "closed_at": T}),
    ("positions", "closed", {"state": "closed", "open_qty": 0}),
    ("positions", "closed", {"open_qty": 0}),
    ("positions", "closed_at", {"state": "closed", "open_qty": 0, "closed_at": EARLIER}),
    ("plan_snapshots", "stop", {"stop": Decimal(0)}),
    ("plan_snapshots", "inputs", {"inputs": []}),
    ("previews", "side", {"side": "short"}),
    ("previews", "segment", {"segment": "margin"}),
    ("previews", "quantity", {"quantity": 0}),
    ("previews", "account_revision", {"account_revision": 0}),
    ("previews", "stop", {"stop": Decimal(-1)}),
    ("previews", "price", {"price": Decimal(0)}),
    ("previews", "side_fields", {"stop": None}),
    ("previews", "side_fields", {"stop": Decimal(200)}),
    ("previews", "side_fields", {"trade_id": "trd_ta"}),
    ("previews", "side_fields", {"side": "sell", "stop": None}),
    ("previews", "side_fields", {"side": "sell", "trade_id": "trd_ta"}),
    ("paper_orders", "side", {"side": "short"}),
    ("paper_orders", "origin", {"origin": "broker"}),
    ("paper_orders", "quantity", {"quantity": 0}),
    ("paper_orders", "preview_id", {"preview_id": None}),
    ("paper_orders", "preview_id", {"origin": "seed"}),
    ("paper_orders", "auto_close_key", {"auto_close_key": "key"}),
    ("paper_orders", "auto_close_key", {"origin": "session_close", "side": "sell"}),
    ("paper_orders", "auto_close_key", {"origin": "session_close", "auto_close_key": "key"}),
    ("fills", "quantity", {"quantity": 0}),
    ("fills", "price", {"price": Decimal(0)}),
    ("ledger", "cash_delta", {"cash_delta": Decimal(0)}),
    ("command_receipts", "operation", {"operation": "broker:order"}),
    ("command_receipts", "status_code", {"status_code": 409}),
    ("command_receipts", "response", {"response": []}),
    ("command_receipts", "result", {"status_code": None}),
    ("command_receipts", "result", {"response": None}),
    ("command_receipts", "order_id", {"order_id": None}),
    ("command_receipts", "order_id", {"operation": "paper:advance"}),
    ("investigations", "mode", {"mode": "live"}),
    ("investigations", "status", {"status": "done"}),
    ("investigations", "revision", {"revision": 0}),
    ("investigations", "request", {"request": []}),
    ("investigations", "versions", {"versions": []}),
    ("investigations", "workflows", {"workflows": ["F06"]}),
    ("investigations", "workflows", {"workflows": ["F01"] * 6}),
    ("investigations", "remaining_models", {"remaining_models": -1}),
    ("investigations", "remaining_models", {"remaining_models": 4}),
    ("investigations", "remaining_tools", {"remaining_tools": -1}),
    ("investigations", "remaining_tools", {"remaining_tools": 9}),
    ("investigations", "clarifications", {"clarifications": 3}),
    ("investigations", "pending_field", PAUSED | {"pending_field": "password"}),
    ("investigations", "pause", {"pending_field": "stop"}),
    ("investigations", "pause", PAUSED),
    ("investigations", "lease", {"lease_until": None}),
    ("investigations", "lease", {"lease_owner": None, "lease_until": None}),
    ("investigations", "lease", PAUSED | {"pending_field": "stop", "deadline_at": T}),
    ("investigations", "lease_epoch", {"lease_epoch": -1}),
    ("investigations", "last_seq", {"last_seq": -1}),
    ("investigations", "finished_at", {"finished_at": T}),
    ("investigations", "finished_at", {"status": "completed"}),
    *(("investigations", "error", FAILED | {"error": error}) for error in BAD_ERRORS),
    ("investigations", "error", {"error": ERROR}),
    ("investigations", "error", {"error": JSON_NULL}),
    *(
        ("investigations", "error", FAILED | {"status": status})
        for status in ("completed", "partial", "cancelled")
    ),
    ("investigation_events", "seq", {"seq": 0}),
    ("investigation_events", "kind", {"kind": "heartbeat"}),
    ("investigation_events", "payload", {"payload": []}),
    ("reports", "body", {"body": []}),
    ("reports", "mode", {"mode": "live"}),
    ("evidence", "purpose", {"purpose": "hindsight"}),
    ("evidence", "snapshot", {"snapshot": []}),
    ("tool_runs", "attempt", {"attempt": 0}),
    ("tool_runs", "outcome", {"outcome": "maybe"}),
    ("tool_runs", "elapsed_ms", {"elapsed_ms": -1}),
]


@pytest.mark.parametrize(("table", "check", "change"), CHECKS)
def test_check_rejects(conn: Connection, table: str, check: str, change: Row) -> None:
    with pytest.raises(IntegrityError) as error:
        add(conn, table, rows("ta")[table] | change)
    assert violated(error) == f"ck_{table}_{check}"


@pytest.mark.parametrize("error", GOOD_ERRORS)
def test_valid_error_is_stored_unchanged_and_fits_the_contract(
    conn: Connection, error: Row
) -> None:
    data = build(conn, "ta", ["principals", "datasets", "accounts", "threads"])
    add(conn, "investigations", data["investigations"] | FAILED | {"error": error})
    stored = conn.scalar(text("SELECT error FROM investigations WHERE account_id = 'acct_ta'"))
    assert stored == error
    Error.model_validate(stored | {"trace_id": "tr_ta"})


def test_error_patterns_agree_with_the_contract_on_each_character(conn: Connection) -> None:
    """The live constraint against Id and Text. No Unicode space lies above U+3000."""
    rule = conn.scalar(
        text("""SELECT pg_get_expr(conbin, conrelid) FROM pg_constraint
            WHERE conname = 'ck_investigations_error'""")
    )
    found = conn.execute(
        text(f"""
        WITH c AS MATERIALIZED (
            SELECT chr(n) AS c FROM generate_series(1, 65535) n WHERE n <= 12543 OR n >= 65024)
        SELECT c,
            (SELECT {rule} FROM (SELECT 'failed' AS status, jsonb_build_object(
                'code', 'a' || c || 'b', 'message', 'm', 'retryable', true) AS error) code),
            (SELECT {rule} FROM (SELECT 'failed' AS status, jsonb_build_object(
                'code', 'a', 'message', c, 'retryable', true) AS error) message)
        FROM c""")
    ).all()

    def accepts(contract: TypeAdapter[str], value: str) -> bool:
        try:
            contract.validate_python(value)
        except ValidationError:
            return False
        return True

    code, message = TypeAdapter(Id), TypeAdapter(Text)
    assert len(found) == 12543 + 512
    assert [
        hex(ord(c))
        for c, in_code, in_message in found
        if (in_code, in_message) != (accepts(code, f"a{c}b"), accepts(message, c))
    ] == []


@pytest.mark.parametrize("first", [{"status": "failed", "finished_at": T}, {"error": ERROR}])
def test_failure_needs_status_and_error_in_one_update(conn: Connection, first: Row) -> None:
    build(conn, "ta", ["principals", "datasets", "accounts", "threads", "investigations"])
    job = update(TABLES["investigations"]).where(
        TABLES["investigations"].c.investigation_id == "inv_ta"
    )
    with pytest.raises(IntegrityError) as error, conn.begin_nested():
        conn.execute(job.values(first))
    assert violated(error) == "ck_investigations_error"
    conn.execute(job.values(FAILED))
    for change in ({"error": ERROR | {"code": "OTHER"}}, {"error": None}, {"error": ERROR}):
        with pytest.raises(IntegrityError) as error, conn.begin_nested():
            conn.execute(job.values(change))
        assert violated(error) == "trg_investigations_final"


@pytest.mark.parametrize(("day", "accepted"), [(15, True), (14, False)])
def test_session_date_is_the_india_date_not_the_utc_date(
    conn: Connection, day: int, accepted: bool
) -> None:
    """00:30 to 01:30 in India on 15 December is still 14 December in UTC."""
    build(conn, "ta", ["datasets"])
    opens = datetime(2026, 12, 14, 19, 0, tzinfo=UTC)
    session = {"dataset_id": "ds_ta", "opens_at": opens, "closes_at": opens + timedelta(hours=1)}
    row = session | {"session_date": date(2026, 12, day)}
    if accepted:
        add(conn, "sessions", row)
        return
    with pytest.raises(IntegrityError) as error:
        add(conn, "sessions", row)
    assert violated(error) == "ck_sessions_session_date"


def test_every_check_has_a_rejected_example() -> None:
    declared = {
        str(constraint.name)
        for table in TABLES.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert declared == {f"ck_{table}_{check}" for table, check, _ in CHECKS}


def test_valid_rows_and_both_segments(conn: Connection) -> None:
    data = build(conn, "ta")
    build(conn, "tb")
    add(
        conn,
        "positions",
        data["positions"] | {"trade_id": "trd_ta2", "segment": "delivery", "state": "unresolved"},
    )
    add(conn, "observations", data["observations"] | {"observation_id": "bar"} | bar())
    split = {"type": "split", "ex_date": "2026-12-14", "ratio": "2:1"}
    action = {"observation_id": "action", "kind": "action", "available_at": EARLIER, "data": split}
    add(conn, "observations", data["observations"] | action)
    sell = {"preview_id": "exit", "side": "sell", "trade_id": "trd_ta", "stop": None}
    add(conn, "previews", data["previews"] | sell)
    conn.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


# A changed primary key plus the change below leaves only the named key in conflict.
UNIQUE: list[tuple[str, str, Row]] = [
    ("principals", "uq_principals_login", {"principal_id": "n"}),
    ("api_keys", "uq_api_keys_digest", {"key_id": "n"}),
    ("datasets", "uq_datasets_name_version", {"dataset_id": "n"}),
    ("accounts", "uq_accounts_principal_id", {"account_id": "n"}),
    ("instruments", "uq_instruments_exchange_symbol", {"instrument_id": "n"}),
    ("observations", "uq_observations_revision", {"observation_id": "n"}),
    (
        "rule_versions",
        "uq_rule_versions_account_id_version",
        {"rule_id": "n", "effective_at": LATER},
    ),
    ("rule_versions", "uq_rule_versions_account_id_effective_at", {"rule_id": "n", "version": 2}),
    ("positions", "uq_positions_active", {"trade_id": "n"}),
    ("positions", "uq_positions_active", {"trade_id": "n", "state": "unresolved"}),
    ("plan_snapshots", "uq_plan_snapshots_trade_id", {"plan_id": "n"}),
    ("paper_orders", "uq_paper_orders_preview_id", {"order_id": "n"}),
    ("fills", "uq_fills_account_id_provider_execution_id", {"fill_id": "n"}),
    ("ledger", "uq_ledger_fill_id", {"entry_id": "n"}),
    ("command_receipts", "pk_command_receipts", {"order_id": None}),
    ("command_receipts", "uq_command_receipts_order_id", {"idempotency_key": "n"}),
    ("investigations", "uq_investigations_trace_id", {"investigation_id": "n"}),
    ("investigation_events", "pk_investigation_events", {"kind": "finding"}),
    ("reports", "pk_reports", {"body": {"changed": True}}),
    ("evidence", "pk_evidence", {"ref": "other"}),
    (
        "tool_runs",
        "uq_tool_runs_investigation_id_logical_call_id_attempt",
        {"run_id": "n"},
    ),
]


@pytest.mark.parametrize(("table", "key", "change"), UNIQUE)
def test_duplicate_rejected(conn: Connection, table: str, key: str, change: Row) -> None:
    data = build(conn, "ta")
    row = data[table] | change
    if table == "command_receipts" and row["order_id"] is None:
        row |= {"status_code": None, "response": None, "committed_at": None}
    with pytest.raises(IntegrityError) as error:
        add(conn, table, row)
    assert isinstance(error.value.orig, errors.UniqueViolation)
    assert violated(error) == key


def test_repeated_session_close_and_terminal_event_rejected(conn: Connection) -> None:
    data = build(conn, "ta")
    close = {"origin": "session_close", "side": "sell", "preview_id": None, "auto_close_key": "k"}
    add(conn, "paper_orders", data["paper_orders"] | close | {"order_id": "c1"})
    end = data["investigation_events"] | {"kind": "terminal"}
    add(conn, "investigation_events", end | {"seq": 2})
    for table, row, key in (
        (
            "paper_orders",
            data["paper_orders"] | close | {"order_id": "c2"},
            "uq_paper_orders_auto_close_key",
        ),
        ("investigation_events", end | {"seq": 3}, "uq_investigation_events_terminal"),
    ):
        with pytest.raises(IntegrityError) as error, conn.begin_nested():
            add(conn, table, row)
        assert violated(error) == key


def test_every_meaningful_unique_key_has_a_rejected_example() -> None:
    declared = set()
    for table in TABLES.values():
        identity = set(table.primary_key.columns.keys())
        for constraint in table.constraints:
            # UNIQUE(account_id, id) only serves as a foreign key target.
            if isinstance(constraint, UniqueConstraint) and not identity <= set(
                constraint.columns.keys()
            ):
                declared.add(str(constraint.name))
        declared |= {str(index.name) for index in table.indexes if index.unique}
    tested = {key for _, key, _ in UNIQUE if key.startswith("uq_")}
    assert declared == tested | {
        "uq_paper_orders_auto_close_key",
        "uq_investigation_events_terminal",
    }


OWNED = [
    pytest.param(name, constraint, id=str(constraint.name))
    for name in ORDERED
    for constraint in TABLES[name].constraints
    if isinstance(constraint, ForeignKeyConstraint) and "account_id" in constraint.column_keys
]


@pytest.mark.parametrize(("table", "key"), OWNED)
def test_foreign_parent_rejected(conn: Connection, table: str, key: ForeignKeyConstraint) -> None:
    parents = ORDERED[: ORDERED.index(table)]
    foreign, own = build(conn, "ta", parents), build(conn, "tb", parents)
    if key.column_keys == ["account_id"]:
        change: Row = {"account_id": "missing"}
    else:
        (column,) = [name for name in key.column_keys if name != "account_id"]
        change = {column: foreign[table][column] or foreign["positions"][column]}
        if table == "previews" and column == "trade_id":
            change |= {"side": "sell", "stop": None}
    with pytest.raises(IntegrityError) as error, conn.begin_nested():
        add(conn, table, own[table] | change)
    assert isinstance(error.value.orig, errors.ForeignKeyViolation)
    assert violated(error) == key.name


def test_account_owned_tables_all_have_an_ownership_key() -> None:
    keyed = {parameter.values[0] for parameter in OWNED}
    assert keyed == {name for name in ORDERED if "account_id" in TABLES[name].columns} - {
        "accounts"
    }


def test_parent_delete_restricted(conn: Connection) -> None:
    build(conn, "ta")
    for table in ("fills", "positions", "accounts"):
        with pytest.raises(IntegrityError) as error, conn.begin_nested():
            conn.execute(text(f"DELETE FROM {table} WHERE account_id = 'acct_ta'"))
        assert isinstance(error.value.orig, errors.RestrictViolation | errors.ForeignKeyViolation)


MONEY = [
    (table.name, column.name)
    for table in TABLES.values()
    for column in table.columns
    if isinstance(column.type, Money)
]


@pytest.mark.parametrize(("table", "column"), MONEY)
@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("NaN", errors.CheckViolation),
        ("Infinity", errors.NumericValueOutOfRange),
        ("-Infinity", errors.NumericValueOutOfRange),
        ("100000000000000", errors.NumericValueOutOfRange),
    ],
)
def test_database_rejects_unusable_money(
    conn: Connection, table: str, column: str, value: str, error: type[Exception]
) -> None:
    with pytest.raises(DBAPIError) as caught:
        add(conn, table, rows("ta")[table] | {column: text(f"'{value}'::numeric")})
    assert isinstance(caught.value.orig, error)


@pytest.mark.parametrize(("table", "column"), MONEY)
def test_model_rejects_scale_nan_and_float(conn: Connection, table: str, column: str) -> None:
    for value in (Decimal("1.0000001"), Decimal("NaN"), Decimal("Infinity"), 1.5):
        with pytest.raises(StatementError, match="money"):
            add(conn, table, rows("ta")[table] | {column: value})


def test_money_keeps_six_digits(conn: Connection) -> None:
    exact = Decimal("99999999999999.999999")
    build(conn, "ta", ["principals", "datasets"])
    add(conn, "accounts", rows("ta")["accounts"] | {"cash": exact})
    assert conn.scalar(text("SELECT cash FROM accounts WHERE account_id = 'acct_ta'")) == exact


FINAL: list[tuple[str, Row, Row]] = [
    (
        "positions",
        {"state": "closed", "open_qty": 0, "closed_at": LATER},
        {"state": "open", "open_qty": 100, "closed_at": None},
    ),
    ("previews", {"consumed_at": T}, {"consumed_at": None}),
    ("command_receipts", {"response": {"order_id": "ord_ta"}}, {"response": {}}),
    *(
        ("investigations", {"status": status, "finished_at": T}, {"revision": 2})
        for status in ("completed", "partial", "cancelled")
    ),
    ("investigations", FAILED, {"revision": 2}),
]


@pytest.mark.parametrize(("table", "finish", "change"), FINAL)
def test_final_row_cannot_change(conn: Connection, table: str, finish: Row, change: Row) -> None:
    before = ORDERED[: ORDERED.index(table)]
    data = build(conn, "ta", before)
    row = data[table]
    if table == "command_receipts":
        empty = dict.fromkeys(("order_id", "status_code", "response", "committed_at"))
        finish = {key: row[key] for key in empty} | finish
        row = row | empty
    add(conn, table, row)
    conn.execute(
        update(TABLES[table]).values(finish).where(TABLES[table].c.account_id == "acct_ta")
    )
    with pytest.raises(IntegrityError) as error:
        conn.execute(
            update(TABLES[table]).values(change).where(TABLES[table].c.account_id == "acct_ta")
        )
    assert violated(error) == f"trg_{table}_final"


def build_fill(conn: Connection, side: str, quantity: int, price: str) -> Row:
    """Everything a ledger entry needs. Returns an otherwise valid entry."""
    parents = [name for name in ORDERED if name not in {"paper_orders", "fills", "ledger"}]
    data = build(conn, "ta", parents[: parents.index("previews") + 1])
    add(conn, "paper_orders", data["paper_orders"] | {"side": side, "quantity": quantity})
    add(conn, "fills", data["fills"] | {"quantity": quantity, "price": Decimal(price)})
    return data["ledger"]


@pytest.mark.parametrize(
    ("side", "delta"),
    [
        ("buy", "20000"),
        ("buy", "-1"),
        ("buy", "-19999.999999"),
        ("buy", "-20000.000001"),
        ("sell", "-20000"),
        ("sell", "19999.999999"),
        ("sell", "1"),
    ],
)
def test_ledger_rejects_wrong_sign_or_amount(conn: Connection, side: str, delta: str) -> None:
    entry = build_fill(conn, side, 100, "200")
    with pytest.raises(IntegrityError) as error:
        add(conn, "ledger", entry | {"cash_delta": Decimal(delta)})
    assert violated(error) == "trg_ledger_amount"


@pytest.mark.parametrize(
    ("side", "quantity", "price", "delta"),
    [
        ("buy", 100, "200", "-20000"),
        ("sell", 100, "205", "20500"),
        ("buy", 3, "0.000001", "-0.000003"),
        ("sell", 7, "14285714285714.142857", "99999999999998.999999"),
    ],
)
def test_ledger_accepts_only_the_exact_amount(
    conn: Connection, side: str, quantity: int, price: str, delta: str
) -> None:
    entry = build_fill(conn, side, quantity, price)
    add(conn, "ledger", entry | {"cash_delta": Decimal(delta)})
    with pytest.raises(IntegrityError) as error:
        conn.execute(text("UPDATE ledger SET cash_delta = -cash_delta WHERE entry_id = 'led_ta'"))
    assert violated(error) == "trg_ledger_amount"


def test_incomplete_receipt_rejected_at_transaction_end(conn: Connection) -> None:
    data = build(conn, "ta", ORDERED[: ORDERED.index("command_receipts")])
    row = data["command_receipts"]
    table = TABLES["command_receipts"]
    empty = dict.fromkeys(("order_id", "status_code", "response", "committed_at"))
    with pytest.raises(IntegrityError) as error, conn.begin_nested():
        add(conn, "command_receipts", row | empty)
        conn.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    assert violated(error) == "trg_command_receipts_complete"
    conn.execute(text("SET CONSTRAINTS ALL DEFERRED"))
    add(conn, "command_receipts", row | empty)
    conn.execute(
        update(table)
        .values({key: row[key] for key in empty})
        .where(table.c.idempotency_key == row["idempotency_key"])
    )
    conn.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_reconciliation_query_detects_each_mismatch(conn: Connection) -> None:
    build(conn, "ta")
    ours = {"acct_ta", "ord_ta", "trd_ta"}
    assert not {row.id for row in conn.execute(UNRECONCILED)} & ours
    conn.execute(text("UPDATE accounts SET cash = cash - 1 WHERE account_id = 'acct_ta'"))
    conn.execute(text("UPDATE fills SET quantity = 99 WHERE fill_id = 'fill_ta'"))
    conn.execute(text("UPDATE positions SET open_qty = 99 WHERE trade_id = 'trd_ta'"))
    assert {row.id for row in conn.execute(UNRECONCILED)} >= ours
