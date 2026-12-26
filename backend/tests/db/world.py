"""One valid committed paper buy and one running investigation per tag, for any database."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, Table, delete, insert, text

from app.db.models import Base

Row = dict[str, Any]
T = datetime(2026, 12, 15, 4, 30, tzinfo=UTC)
LATER = T + timedelta(hours=1)
TABLES = Base.metadata.tables
FAILED: Row = {
    "status": "failed",
    "finished_at": T,
    "error": {
        "code": "SOURCE_UNAVAILABLE",
        "message": "The trade records could not be read. Start a new investigation later.",
        "retryable": True,
    },
}
ORDERED = [table.name for table in Base.metadata.sorted_tables]


def rows(tag: str) -> dict[str, Row]:
    account = {"account_id": f"acct_{tag}"}
    job = account | {"investigation_id": f"inv_{tag}"}
    return {
        "principals": {
            "principal_id": f"pr_{tag}",
            "login": f"login-{tag}",
            "password_hash": "$argon2id$unusable",
            "role": "learner",
            "active": True,
            "token_version": 1,
        },
        "api_keys": {
            "key_id": f"key_{tag}",
            "principal_id": f"pr_{tag}",
            "digest": f"digest_{tag}",
            "scopes": ["portfolio:read"],
        },
        "datasets": {
            "dataset_id": f"ds_{tag}",
            "name": f"ds_{tag}",
            "version": "v1",
            "provenance": "synthetic",
            "content_hash": "hash",
        },
        "accounts": account
        | {
            "principal_id": f"pr_{tag}",
            "dataset_id": f"ds_{tag}",
            "opening_cash": Decimal("100000"),
            "cash": Decimal("80000"),
            "replay_at": T,
            "revision": 2,
        },
        "sessions": {
            "dataset_id": f"ds_{tag}",
            "session_date": T.date(),
            "opens_at": T,
            "closes_at": LATER,
        },
        "instruments": {
            "instrument_id": f"ins_{tag}",
            "exchange": "NSE",
            "symbol": f"SYM_{tag}",
            "currency": "INR",
        },
        "observations": {
            "observation_id": f"q_{tag}",
            "dataset_id": f"ds_{tag}",
            "instrument_id": f"ins_{tag}",
            "provider": "fixture-a",
            "mode": "offline_replay",
            "kind": "quote",
            "interval_code": "event",
            "basis": "comparable",
            "observed_at": T,
            "available_at": T,
            "source_revision": "v1",
            "data": {"price": "200.00"},
        },
        "rule_versions": account
        | {"rule_id": f"rule_{tag}", "version": 1, "effective_at": T, "config": {}},
        "positions": account
        | {
            "trade_id": f"trd_{tag}",
            "instrument_id": f"ins_{tag}",
            "segment": "intraday",
            "state": "open",
            "original_qty": 100,
            "open_qty": 100,
            "opened_at": T,
            "closed_at": None,
            "origin": "simulated",
        },
        "plan_snapshots": account
        | {
            "plan_id": f"plan_{tag}",
            "trade_id": f"trd_{tag}",
            "rule_id": f"rule_{tag}",
            "decision_at": T,
            "stop": Decimal("190"),
            "inputs": {},
        },
        "previews": account
        | {
            "preview_id": f"pv_{tag}",
            "principal_id": f"pr_{tag}",
            "instrument_id": f"ins_{tag}",
            "trade_id": None,
            "side": "buy",
            "segment": "intraday",
            "quantity": 100,
            "stop": Decimal("190"),
            "rule_id": f"rule_{tag}",
            "quote_id": f"q_{tag}",
            "price": Decimal("200"),
            "replay_at": T,
            "account_revision": 1,
            "expires_at": LATER,
            "consumed_at": None,
        },
        "paper_orders": account
        | {
            "order_id": f"ord_{tag}",
            "trade_id": f"trd_{tag}",
            "preview_id": f"pv_{tag}",
            "side": "buy",
            "quantity": 100,
            "origin": "user",
            "executed_at": T,
            "auto_close_key": None,
        },
        "fills": account
        | {
            "fill_id": f"fill_{tag}",
            "order_id": f"ord_{tag}",
            "provider": "simulator",
            "execution_id": f"x_{tag}",
            "quantity": 100,
            "price": Decimal("200"),
            "executed_at": T,
        },
        "ledger": account
        | {
            "entry_id": f"led_{tag}",
            "fill_id": f"fill_{tag}",
            "cash_delta": Decimal("-20000"),
            "posted_at": T,
        },
        "command_receipts": account
        | {
            "principal_id": f"pr_{tag}",
            "operation": "paper:confirm",
            "idempotency_key": f"key-{tag}",
            "request_hash": "hash",
            "order_id": f"ord_{tag}",
            "status_code": 201,
            "response": {},
            "committed_at": T,
        },
        "threads": account | {"thread_id": f"th_{tag}", "updated_at": T},
        "investigations": job
        | {
            "thread_id": f"th_{tag}",
            "trace_id": f"tr_{tag}",
            "mode": "offline_replay",
            "dataset_id": f"ds_{tag}",
            "as_of": T,
            "status": "running",
            "revision": 1,
            "request": {},
            "workflows": ["F01", "F02"],
            "versions": {},
            "remaining_models": 3,
            "remaining_tools": 8,
            "clarifications": 0,
            "pending_field": None,
            "deadline_at": LATER,
            "lease_owner": "worker",
            "lease_epoch": 1,
            "lease_until": LATER,
            "last_seq": 1,
            "finished_at": None,
        },
        "investigation_events": job | {"seq": 1, "kind": "queued", "payload": {}},
        "reports": job | {"schema_version": "v1", "body": {}, "mode": "offline_replay"},
        "evidence": job
        | {
            "evidence_id": "E1",
            "observation_id": f"q_{tag}",
            "ref": "fixture/buy",
            "source_at": T,
            "available_at": T,
            "purpose": "decision",
            "snapshot": {},
        },
        "tool_runs": job
        | {
            "run_id": f"run_{tag}",
            "logical_call_id": "call",
            "attempt": 1,
            "alias": "read_trades",
            "outcome": "ok",
            "elapsed_ms": 1,
        },
    }


def add(connection: Connection, table: str, row: Row) -> None:
    connection.execute(insert(TABLES[table]).values(row))


def build(connection: Connection, tag: str, names: Iterable[str] = ORDERED) -> dict[str, Row]:
    """Insert the named tables in dependency order."""
    data = rows(tag)
    wanted = set(names)
    for name in ORDERED:
        if name in wanted:
            add(connection, name, data[name])
    return data


def purge(connection: Connection, account: Row) -> None:
    """Delete exactly one account with its principal, dataset and instrument, children first."""
    keys = {key: account[key] for key in ("account_id", "dataset_id", "principal_id")}
    keys["instrument_id"] = account.get("instrument_id", "")
    for table in reversed(Base.metadata.sorted_tables):
        connection.execute(delete(table).where(_owner(table, keys)))


def _owner(table: Table, keys: dict[str, str]) -> Any:
    column = next(name for name in keys if name in table.columns)
    return table.columns[column] == keys[column]


# DATABASE_SCHEMA section 4. Returns one row per account, order or position that disagrees.
UNRECONCILED = text("""
SELECT 'cash' AS total, a.account_id AS id FROM accounts a
WHERE a.cash <> a.opening_cash
    + coalesce((SELECT sum(l.cash_delta) FROM ledger l WHERE l.account_id = a.account_id), 0)
UNION ALL
SELECT 'order', o.order_id FROM paper_orders o
WHERE o.quantity IS DISTINCT FROM
    (SELECT sum(f.quantity) FROM fills f WHERE f.order_id = o.order_id)
UNION ALL
SELECT 'position', p.trade_id FROM positions p
WHERE p.open_qty IS DISTINCT FROM
    (SELECT sum(CASE o.side WHEN 'buy' THEN o.quantity ELSE -o.quantity END)
     FROM paper_orders o WHERE o.trade_id = p.trade_id)
""")
