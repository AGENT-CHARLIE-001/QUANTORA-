"""Committed work: competing connections, the async session and the real application role.

Each test commits only rows with its own random tag and deletes exactly those afterwards.
"""

import asyncio
import json
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest
from psycopg import errors
from sqlalchemy import Connection, Engine, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from app.contracts.investigations import Failed
from app.db.engine import create_engine, session_factory
from app.db.models import Account, Principal
from tests.db.world import FAILED, ORDERED, TABLES, UNRECONCILED, Row, T, add, build, purge, rows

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
BACKEND = Path(__file__).resolve().parents[2]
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


OUTPUT_OPTIONS = [
    [],
    ["--tb=long"],
    ["--showlocals"],
    ["-vv"],
    ["-vv", "--tb=long", "--showlocals", "--full-trace"],
]


@pytest.mark.parametrize("variable", ["QUANTORA_APP_PASSWORD", "PGPASSWORD"])
def test_failed_login_never_prints_the_password(
    monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    """Runs one test in a child pytest with a dummy password that PostgreSQL refuses."""
    dummy = "dummy-canary-password"
    # Set in place. An env argument would put every real password in a printable frame.
    monkeypatch.setenv("QUANTORA_APP_PASSWORD", dummy)
    monkeypatch.setenv(variable, dummy)
    monkeypatch.setenv("QUANTORA_DB_TESTS_STRICT", "1")
    child = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]
    child.append("tests/db/test_live.py::test_app_role_completes_a_buy")

    def run(options: list[str]) -> tuple[int, str]:
        done = subprocess.run(
            [*child, *options], cwd=BACKEND, capture_output=True, text=True, timeout=180
        )
        return done.returncode, done.stdout + done.stderr

    with ThreadPoolExecutor(len(OUTPUT_OPTIONS)) as pool:
        results = list(pool.map(run, OUTPUT_OPTIONS))
    for options, (code, output) in zip(OUTPUT_OPTIONS, results, strict=True):
        assert code == 1, options
        assert dummy not in output, f"password printed with {options}"
        assert "OperationalError" in output
        assert "password authentication failed for user" in output
        assert "1 error" in output and "skipped" not in output


def test_failed_job_reads_back_as_the_contract_response(app_engine: Engine, tag: str) -> None:
    jobs = TABLES["investigations"]
    mine = (jobs.c.account_id == f"acct_{tag}") & (jobs.c.investigation_id == f"inv_{tag}")
    with app_engine.begin() as connection:
        build(connection, tag, ["threads", "investigations"])
    with app_engine.begin() as connection:
        changed = connection.execute(update(jobs).values(FAILED).where(mine)).rowcount
    assert changed == 1
    with app_engine.connect() as connection:
        row = connection.execute(select(jobs).where(mine)).one()._asdict()
    job = Failed.model_validate_json(
        json.dumps(
            {name: row[name] for name in Failed.model_fields if name != "error"}
            | {"as_of": row["as_of"].isoformat()}
            | {"error": row["error"] | {"trace_id": row["trace_id"]}}
        )
    )
    assert job.error.model_dump(exclude={"trace_id"}, exclude_none=True) == FAILED["error"]
    assert (job.status, job.error.trace_id) == ("failed", f"tr_{tag}")


def test_failed_job_cannot_cross_accounts(app_engine: Engine, engine: Engine, tag: str) -> None:
    """The keys refuse a foreign thread. Row filtering by owner stays with the service."""
    other = f"{tag}x"
    with engine.begin() as connection:
        foreign = build(connection, other, ["principals", "datasets", "accounts", "threads"])
    try:
        job = rows(tag)["investigations"] | FAILED
        with app_engine.connect() as connection:
            with pytest.raises(IntegrityError) as error, connection.begin_nested():
                add(connection, "investigations", job | {"thread_id": f"th_{other}"})
            assert isinstance(error.value.orig, errors.ForeignKeyViolation)
            build(connection, tag, ["threads", "investigations"])
            jobs = TABLES["investigations"]
            theirs = update(jobs).values(FAILED).where(jobs.c.account_id == f"acct_{other}")
            assert connection.execute(theirs).rowcount == 0
            with pytest.raises(ProgrammingError) as denied:
                connection.execute(update(jobs).values(FAILED | {"account_id": f"acct_{other}"}))
            assert isinstance(denied.value.orig, errors.InsufficientPrivilege)
    finally:
        with engine.begin() as connection:
            purge(connection, foreign["accounts"] | foreign["instruments"])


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
                expected = os.environ["PGUSER"]
                assert await session.scalar(text("SELECT current_user")) == expected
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
    connection.execute(select(TABLES["accounts"]).where(account).with_for_update(key_share=True))
    preview = TABLES["previews"].c.preview_id == f"pv_{tag}"
    connection.execute(select(TABLES["previews"]).where(preview).with_for_update(key_share=True))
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


@pytest.mark.parametrize("delta", ["20000", "-1"])
def test_app_role_cannot_post_a_wrong_ledger_amount(
    app_engine: Engine, tag: str, delta: str
) -> None:
    data = rows(tag)
    with app_engine.connect() as connection:
        for name in ("positions", "previews", "paper_orders", "fills"):
            add(connection, name, data[name])
        with pytest.raises(IntegrityError) as error:
            add(connection, "ledger", data["ledger"] | {"cash_delta": Decimal(delta)})
    assert isinstance(error.value.orig, errors.IntegrityConstraintViolation)
    assert error.value.orig.diag.constraint_name == "trg_ledger_amount"


def wait_for_blocked(connection: Connection, pids: list[int], count: int) -> None:
    """Return once this many of the given backends wait on a lock."""
    query = text("""SELECT count(*) FROM unnest(CAST(:pids AS int[])) pid
        WHERE cardinality(pg_blocking_pids(pid)) > 0""")
    deadline = time.monotonic() + 15
    while (blocked := connection.scalar(query, {"pids": pids})) != count:
        assert time.monotonic() < deadline, f"{blocked} of {count} competitors waited"
        time.sleep(0.02)


def confirm(app_engine: Engine, tag: str, n: int, start: Barrier, pids: list[int]) -> str:
    """The documented lock order for one key. Not the P2-04 service."""
    data = rows(tag)
    own = {"idempotency_key": f"key-{tag}-{n}", "request_hash": f"hash-{n}"}
    accounts, previews = TABLES["accounts"], TABLES["previews"]
    receipts = TABLES["command_receipts"]
    with app_engine.connect() as connection:
        pids.append(connection.scalar(text("SELECT pg_backend_pid()")) or 0)
        add(connection, "command_receipts", data["command_receipts"] | PENDING | own)
        # Every competitor now holds KEY SHARE on the account through its receipt.
        start.wait(timeout=15)
        connection.execute(
            select(accounts.c.revision)
            .where(accounts.c.account_id == f"acct_{tag}")
            .with_for_update(key_share=True)
        ).one()
        consumed = connection.execute(
            select(previews.c.consumed_at)
            .where(previews.c.preview_id == f"pv_{tag}")
            .with_for_update(key_share=True)
        ).scalar_one()
        if consumed is not None:
            connection.rollback()
            return "consumed"
        wait_for_blocked(connection, pids, start.parties - 1)
        for name in ("positions", "plan_snapshots", "paper_orders", "fills", "ledger"):
            add(connection, name, data[name])
        connection.execute(
            update(accounts)
            .values(cash=accounts.c.cash - 20000, revision=accounts.c.revision + 1)
            .where(accounts.c.account_id == f"acct_{tag}")
        )
        connection.execute(
            update(previews).values(consumed_at=T).where(previews.c.preview_id == f"pv_{tag}")
        )
        connection.execute(
            update(receipts)
            .values({key: data["command_receipts"][key] for key in PENDING})
            .where(receipts.c.idempotency_key == own["idempotency_key"])
        )
        connection.commit()
        return "confirmed"


@pytest.mark.parametrize("_round", range(5))
def test_distinct_keys_on_one_preview_have_one_effect(
    app_engine: Engine, engine: Engine, tag: str, _round: int
) -> None:
    """Losers wait, then see the consumed preview. A deadlock would surface as an exception."""
    keys = 6
    with engine.begin() as connection:
        add(connection, "previews", rows(tag)["previews"])
        connection.execute(
            text("UPDATE accounts SET cash = opening_cash WHERE account_id = :id"),
            {"id": f"acct_{tag}"},
        )
    start, pids = Barrier(keys), list[int]()
    with ThreadPoolExecutor(keys) as pool:
        jobs = [pool.submit(confirm, app_engine, tag, n, start, pids) for n in range(keys)]
        outcomes = sorted(job.result(timeout=60) for job in jobs)
    assert outcomes == ["confirmed"] + ["consumed"] * (keys - 1)
    with engine.connect() as connection:
        counts = {
            name: connection.scalar(
                text(f"SELECT count(*) FROM {name} WHERE account_id = :id"), {"id": f"acct_{tag}"}
            )
            for name in ("positions", "paper_orders", "fills", "ledger", "command_receipts")
        }
        account = connection.execute(
            text("SELECT cash, revision FROM accounts WHERE account_id = :id"),
            {"id": f"acct_{tag}"},
        ).one()
        wrong = {row.id for row in connection.execute(UNRECONCILED)}
    assert set(counts.values()) == {1}, counts
    assert tuple(account) == (80000, 3)
    assert not wrong & {f"acct_{tag}", f"ord_{tag}", f"trd_{tag}"}


def test_for_update_on_the_account_deadlocks(app_engine: Engine, tag: str) -> None:
    """Control: the same start with FOR UPDATE fails, so the test above can detect it."""
    start = Barrier(2)

    def attempt(n: int) -> str:
        own = {"idempotency_key": f"key-{tag}-{n}"}
        with app_engine.connect() as connection:
            add(connection, "command_receipts", rows(tag)["command_receipts"] | PENDING | own)
            start.wait(timeout=15)
            try:
                connection.execute(
                    text("SELECT 1 FROM accounts WHERE account_id = :id FOR UPDATE"),
                    {"id": f"acct_{tag}"},
                )
            except OperationalError as error:
                assert isinstance(error.orig, errors.DeadlockDetected)
                return "deadlock"
            return "locked"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["deadlock", "locked"]


def test_account_lock_serialises_writers_without_losing_cash(
    app_engine: Engine, engine: Engine, tag: str
) -> None:
    """Control: FOR NO KEY UPDATE still excludes a second writer that computes from a read."""
    accounts = TABLES["accounts"]
    mine = accounts.c.account_id == f"acct_{tag}"
    read = select(accounts.c.cash).where(mine).with_for_update(key_share=True)

    def spend(connection: Connection, amount: int) -> None:
        cash = connection.execute(read).scalar_one()
        connection.execute(update(accounts).values(cash=cash - amount).where(mine))

    with (
        app_engine.connect() as first,
        app_engine.connect() as second,
        ThreadPoolExecutor(1) as pool,
    ):
        waiting = second.scalar(text("SELECT pg_backend_pid()")) or 0
        spend(first, 1000)
        other = pool.submit(spend, second, 500)
        wait_for_blocked(first, [waiting], 1)
        first.commit()
        other.result(timeout=15)
        second.commit()
    with engine.connect() as connection:
        assert connection.scalar(select(accounts.c.cash).where(mine)) == 80000 - 1500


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
        "UPDATE investigations SET trace_id = 'other'",
        "ALTER TABLE investigations DROP CONSTRAINT ck_investigations_error",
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
        "CREATE TEMPORARY TABLE intruder (id int)",
        "SELECT 1 AS id INTO TEMPORARY intruder",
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
