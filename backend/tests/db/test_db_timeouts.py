"""Limits of the application engine, against a healthy server and one that stopped answering."""

import asyncio
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from psycopg import errors
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.db.engine import (
    ANSWER,
    CLEANUP,
    CONNECT,
    LOCK,
    POOL,
    STATEMENT,
    _cancels,
    create_engine,
    session_factory,
)

SLACK = 1.5
SLOW = text("SELECT pg_sleep(60)")


class Freezer:
    """A relay to the server. Once frozen it still accepts connections and data, like a paused
    container, but nothing is answered."""

    def __init__(self) -> None:
        self.running = asyncio.Event()
        self.running.set()

    async def relay(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                await self.running.wait()
                writer.write(data)
        finally:
            writer.close()

    async def accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await self.running.wait()
        host, port = self.server
        far_reader, far_writer = await asyncio.open_connection(host, port)
        await asyncio.gather(
            self.relay(reader, far_writer), self.relay(far_reader, writer), return_exceptions=True
        )

    server = ("", 0)


@asynccontextmanager
async def frozen_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncEngine, Freezer]]:
    freezer = Freezer()
    freezer.server = (os.environ.get("PGHOST", "127.0.0.1"), int(os.environ.get("PGPORT", "5432")))
    listener = await asyncio.start_server(freezer.accept, "127.0.0.1", 0)
    with monkeypatch.context() as patch:
        patch.setenv("PGHOST", "127.0.0.1")
        patch.setenv("PGPORT", str(listener.sockets[0].getsockname()[1]))
        engine = create_engine()
        try:
            yield engine, freezer
        finally:
            freezer.running.set()
            await engine.dispose()
            listener.close()


def run(work: Awaitable[None]) -> None:
    async def main() -> None:
        await work

    # psycopg async needs a selector loop on Windows. It is already the default elsewhere.
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)


async def elapsed(work: Awaitable[object]) -> float:
    start = time.monotonic()
    await work
    return time.monotonic() - start


def test_healthy_server_enforces_each_limit(engine: Engine) -> None:
    """At the same time, because together they would take 18 seconds."""

    async def statement() -> None:
        own = create_engine()
        async with own.connect() as connection:
            with pytest.raises(OperationalError) as error:
                await connection.execute(SLOW)
            assert isinstance(error.value.orig, errors.QueryCanceled)
            await connection.rollback()
            # The connection survives, because the server ended the statement itself.
            assert await connection.scalar(text("SELECT 1")) == 1
        await own.dispose()

    async def lock() -> None:
        own = create_engine()
        key = text("SELECT pg_advisory_xact_lock(20261230)")
        async with own.connect() as holder, own.connect() as waiter:
            await holder.execute(key)
            with pytest.raises(OperationalError) as error:
                await waiter.execute(key)
            assert isinstance(error.value.orig, errors.LockNotAvailable)
        await own.dispose()

    async def pool() -> None:
        own = create_engine()
        held = [await own.connect() for _ in range(15)]  # SQLAlchemy's default 5 and 10 more.
        with pytest.raises(PoolTimeout):
            await own.connect()
        for connection in held:
            await connection.close()
        await own.dispose()

    async def main() -> None:
        times = await asyncio.gather(elapsed(statement()), elapsed(lock()), elapsed(pool()))
        for taken, limit in zip(times, (STATEMENT, LOCK, POOL), strict=True):
            assert limit <= taken < limit + 2 * SLACK, times

    assert (CONNECT, POOL, LOCK, STATEMENT) == (5, 5, 3, 10)
    run(main())


def test_frozen_server_ends_every_wait(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    async def main() -> None:
        async with frozen_engine(monkeypatch) as (own, freezer):
            connection = await own.connect()
            await connection.execute(text("SELECT 1"))
            freezer.running.clear()

            async def statement() -> None:
                with pytest.raises(OperationalError, match="did not answer in time"):
                    await connection.execute(text("SELECT 1"))
                await connection.close()

            async def connect() -> None:
                with pytest.raises(OperationalError, match="did not accept in time"):
                    await own.connect()

            answered, connected = await asyncio.gather(elapsed(statement()), elapsed(connect()))
            assert ANSWER <= answered < ANSWER + SLACK
            assert CONNECT <= connected < CONNECT + SLACK

    run(main())


async def nothing_left() -> None:
    """Only the background request to stop a statement outlives a cancelled wait, and it ends."""
    await asyncio.wait_for(asyncio.gather(*_cancels), CONNECT + SLACK)
    ours = {task for task in asyncio.all_tasks() if "Freezer" not in repr(task)}
    assert ours == {asyncio.current_task()}


async def _select(own: AsyncEngine) -> object:
    async with own.connect() as connection:
        return await connection.scalar(text("SELECT 1"))


@pytest.mark.parametrize("stage", ["connect", "pooled", "statement", "commit", "pool"])
def test_deadline_holds_on_a_frozen_server(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    """The earlier measurement was 9.3 seconds beyond the caller's limit (I-3)."""

    async def main() -> None:
        async with frozen_engine(monkeypatch) as (own, freezer):
            held = []
            if stage == "pooled":
                await _select(own)
            if stage in ("statement", "commit"):
                held = [await own.connect()]
                await held[0].execute(text("SELECT 1"))
            if stage == "pool":
                held = [await own.connect() for _ in range(15)]
            freezer.running.clear()

            async def work() -> None:
                with pytest.raises(TimeoutError):
                    async with asyncio.timeout(1):
                        if stage == "statement":
                            await held[0].execute(text("SELECT 1"))
                        elif stage == "commit":
                            await held[0].commit()
                        else:
                            await _select(own)

            assert 1 <= await elapsed(work()) < 1.5
            await nothing_left()  # Also while the server stays frozen.
            freezer.running.set()
            assert await elapsed(asyncio.gather(*(c.close() for c in held))) < 1
            # Nothing broken is left in the pool.
            assert await _select(own) == 1

    run(main())


@pytest.mark.parametrize("ending", ["frozen", "already late"])
@pytest.mark.parametrize("block", ["session", "connect", "session begin", "engine begin"])
def test_deadline_holds_while_leaving_a_block(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, block: str, ending: str
) -> None:
    """SQLAlchemy leaves in a task of its own, which the caller's cancellation does not reach."""

    async def main() -> None:
        async with frozen_engine(monkeypatch) as (own, freezer):
            sessions = session_factory(own)
            blocks: dict[str, Callable[[], Any]] = {
                "session": sessions,
                "connect": own.connect,
                "session begin": sessions.begin,
                "engine begin": own.begin,
            }

            backend = text("SELECT pg_backend_pid()")
            seen = []

            async def work() -> None:
                with pytest.raises(TimeoutError):
                    async with asyncio.timeout(1), blocks[block]() as opened:
                        seen.append(await opened.scalar(backend))
                        freezer.running.clear()
                        if ending == "already late":
                            await asyncio.sleep(30)

            assert 1 <= await elapsed(work()) < 1.5 + CLEANUP
            freezer.running.set()
            async with own.connect() as connection:
                assert await connection.scalar(backend) != seen[0]
            # Neither lost nor kept: the broken connection has left the pool.
            pool = own.pool
            assert isinstance(pool, AsyncAdaptedQueuePool)
            assert (pool.checkedout(), pool.checkedin()) == (0, 1)
            await nothing_left()

    run(main())


def test_a_late_caller_of_a_healthy_server_keeps_the_connection(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also: the next user of a connection is not stopped for the sake of the previous one."""

    async def main() -> None:
        async with frozen_engine(monkeypatch) as (own, freezer):
            backend = text("SELECT pg_backend_pid()")
            seen, opened = [], asyncio.Event()

            async def late() -> None:
                async with own.connect() as connection:
                    seen.append(await connection.scalar(backend))
                    opened.set()
                    await asyncio.sleep(30)

            task = asyncio.create_task(late())
            await opened.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert task.cancelling()
            # The pool tests the connection before it has a new user. A slow answer is waited for.
            freezer.running.clear()
            asyncio.get_running_loop().call_later(CLEANUP + 0.5, freezer.running.set)
            async with own.connect() as connection:
                await connection.execute(text(f"SELECT pg_sleep({CLEANUP + 0.5})"))
                assert await connection.scalar(backend) == seen[0]

    run(main())


def test_deadline_also_stops_the_statement_on_the_server(engine: Engine) -> None:
    running = text("""SELECT count(*) FROM pg_stat_activity
        WHERE usename = current_user AND state = 'active' AND query = 'SELECT pg_sleep(60)'""")

    async def main() -> None:
        own = create_engine()
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(1), own.connect() as connection:
                await connection.execute(SLOW)
        stopped = time.monotonic() + 3  # Well before the statement limit.
        async with own.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            while await connection.scalar(running):
                assert time.monotonic() < stopped, "the statement still runs"
                await asyncio.sleep(0.05)
        await own.dispose()

    run(main())
