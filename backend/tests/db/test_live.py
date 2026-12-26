"""Committed work: competing connections, the async session and the real application role.

Each test commits only rows with its own random tag and deletes exactly those afterwards.
"""

import asyncio
import os
import secrets
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from psycopg import errors
from sqlalchemy import Connection, Engine, select, text, update
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.db.engine import create_engine, session_factory
from app.db.models import Account, Principal
from tests.db.world import ORDERED, TABLES, UNRECONCILED, Row, T, add, build, purge, rows

SETUP = [
    "principals",
    "api_keys",
    "datasets",
    "accounts",
    "sessions",
    "instruments",
    "observations",
    "rule_versions",
]
PENDING = dict.fromkeys(("order_id", "status_code", "response", "committed_at"))


@pytest.fixture
def tag(engine: Engine) -> Iterator[str]:
    """Commit an account ready to trade, then remove it."""
    tag = secrets.token_hex(6)
    with engine.begin() as connection:
        data = build(connection, tag, SETUP)
    yield tag
    with engine.begin() as connection:
        purge(connection, data["accounts"] | data["instruments"])


RACES: list[tuple[str, str, str, Row]] = [
    ("positions", "trade_id", "uq_positions_active", {}),
    ("paper_orders", "order_id", "uq_paper_orders_preview_id", {}),
    (
        "paper_orders",
        "order_id",
        "uq_paper_orders_auto_close_key",
        {"origin": "session_close", "side": "sell", "preview_id": None},
    ),
    ("fills", "fill_id", "uq_fills_account_id_provider_execution_id", {}),
    ("ledger", "entry_id", "uq_ledger_fill_id", {}),
    ("command_receipts", "request_hash", "pk_command_receipts", {}),
]


@pytest.mark.parametrize("winner_commits", [True, False])
@pytest.mark.parametrize(("table", "column", "key", "change"), RACES)
def test_two_connections_race(
    engine: Engine,
    tag: str,
    table: str,
    column: str,
    key: str,
    change: Row,
    winner_commits: bool,
) -> None:
    """The second writer waits for the first, then conflicts, or succeeds after a rollback."""
    with engine.begin() as connection:
        data = rows(tag)
        for name in ORDERED[: ORDERED.index(table)]:
            if name not in SETUP:
                add(connection, name, data[name])
    row = data[table] | change
    if "auto_close" in key:
        row["auto_close_key"] = f"{tag}:close"

    with engine.connect() as first, engine.connect() as second, ThreadPoolExecutor(1) as pool:
        waiting = second.scalar(text("SELECT pg_backend_pid()"))
        add(first, table, row | {column: f"one_{tag}"})
        loser = pool.submit(add, second, table, row | {column: f"two_{tag}"})
        deadline = time.monotonic() + 10
        blocked = text("SELECT cardinality(pg_blocking_pids(:pid))")
        while not first.scalar(blocked, {"pid": waiting}) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert first.scalar(blocked, {"pid": waiting}), "second writer did not wait"
        if winner_commits:
            first.commit()
            with pytest.raises(IntegrityError) as error:
                loser.result(timeout=10)
            assert isinstance(error.value.orig, errors.UniqueViolation)
            assert error.value.orig.diag.constraint_name == key
            second.rollback()
        else:
            first.rollback()
            loser.result(timeout=10)
            second.commit()

    with engine.connect() as connection:
        survivors = connection.scalars(
            select(TABLES[table].c[column]).where(TABLES[table].c.account_id == f"acct_{tag}")
        ).all()
    assert f"{'one' if winner_commits else 'two'}_{tag}" in survivors
    assert f"{'two' if winner_commits else 'one'}_{tag}" not in survivors


def test_incomplete_receipt_fails_at_commit(engine: Engine, tag: str) -> None:
    with engine.connect() as connection:
        add(connection, "command_receipts", rows(tag)["command_receipts"] | PENDING)
        with pytest.raises(IntegrityError) as error:
            connection.commit()
    assert isinstance(error.value.orig, errors.IntegrityConstraintViolation)
    with engine.connect() as connection:
        table = TABLES["command_receipts"]
        query = select(table).where(table.c.account_id == f"acct_{tag}")
        assert connection.execute(query).all() == []


def test_async_session_round_trip(tag: str) -> None:
    async def run() -> None:
        engine = create_engine()
        try:
            async with session_factory(engine)() as session:
                account = await session.get_one(Account, f"acct_{tag}")
                owner = await session.get_one(Principal, account.principal_id)
                assert (account.revision, owner.role) == (2, "learner")
                assert await session.scalar(text("SELECT current_user")) == os.environ["PGUSER"]
                account.revision += 1
                await session.flush()
                await session.rollback()
            async with session_factory(engine)() as session:
                assert (await session.get_one(Account, f"acct_{tag}")).revision == 2
        finally:
            await engine.dispose()

    # psycopg async needs a selector loop on Windows. It is already the default elsewhere.
    asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)


def buy(connection: Connection, tag: str) -> None:
    """The LLD section 4 write order, in one transaction."""
    data = rows(tag)
    account = TABLES["accounts"].c.account_id == f"acct_{tag}"
    add(connection, "command_receipts", data["command_receipts"] | PENDING)
    connection.execute(select(TABLES["accounts"]).where(account).with_for_update()).one()
    preview = TABLES["previews"].c.preview_id == f"pv_{tag}"
    connection.execute(select(TABLES["previews"]).where(preview).with_for_update()).one()
    for name in ("positions", "plan_snapshots", "paper_orders", "fills", "ledger"):
        add(connection, name, data[name])
    connection.execute(update(TABLES["accounts"]).values(cash=80000, revision=3).where(account))
    connection.execute(update(TABLES["previews"]).values(consumed_at=T).where(preview))
    receipts = TABLES["command_receipts"]
    connection.execute(
        update(receipts)
        .values({key: data["command_receipts"][key] for key in PENDING})
        .where(receipts.c.account_id == f"acct_{tag}")
    )


def test_app_role_completes_a_buy(app_engine: Engine, engine: Engine, tag: str) -> None:
    with app_engine.begin() as connection:
        assert connection.scalar(text("SELECT current_user")) == "quantora_app"
        add(connection, "previews", rows(tag)["previews"])
    with app_engine.begin() as connection:
        buy(connection, tag)
    with engine.connect() as connection:
        wrong = {row.id for row in connection.execute(UNRECONCILED)}
    assert not wrong & {f"acct_{tag}", f"ord_{tag}", f"trd_{tag}"}


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ledger SET cash_delta = 1",
        "UPDATE fills SET price = 1",
        "UPDATE rule_versions SET version = 9",
        "UPDATE reports SET mode = 'connected_evaluation'",
        "UPDATE investigation_events SET seq = 9",
        "UPDATE accounts SET opening_cash = 1",
        "UPDATE accounts SET principal_id = 'other'",
        "UPDATE positions SET account_id = 'other'",
        "UPDATE previews SET price = 1",
        "UPDATE command_receipts SET request_hash = 'x'",
        "UPDATE investigations SET account_id = 'other'",
        "UPDATE principals SET role = 'reviewer'",
        "UPDATE observations SET basis = 'x'",
        "UPDATE alembic_version SET version_num = 'x'",
        "SELECT * FROM alembic_version",
        "DELETE FROM ledger",
        "DELETE FROM fills",
        "DELETE FROM accounts",
        "DELETE FROM command_receipts",
        "DELETE FROM alembic_version",
        "TRUNCATE ledger",
        "INSERT INTO datasets VALUES ('x', 'x', 'x', 'synthetic', 'x')",
        "INSERT INTO api_keys VALUES ('x', 'x', 'x', ARRAY['paper:confirm'])",
        "CREATE TABLE public.intruder (id int)",
        "CREATE INDEX intruder ON ledger (cash_delta)",
        "ALTER TABLE ledger DROP CONSTRAINT uq_ledger_fill_id",
        "ALTER TABLE ledger DISABLE TRIGGER ALL",
        "DROP TRIGGER trg_command_receipts_complete ON command_receipts",
        "DROP TABLE ledger",
        "SET ROLE quantora_migrator",
        "SET session_replication_role = replica",
    ],
)
def test_app_role_denied(app_engine: Engine, statement: str) -> None:
    with app_engine.connect() as connection, pytest.raises(ProgrammingError) as error:
        connection.execute(text(statement))
    assert isinstance(error.value.orig, errors.InsufficientPrivilege)
