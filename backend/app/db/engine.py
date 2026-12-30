"""Async engine and session factory. The caller owns disposal at shutdown.

libpq reads PGHOST, PGUSER, PGPASSWORD and PGDATABASE itself, so credentials never enter a URL
or a repr. On Windows, psycopg async needs a selector event loop.

Every wait is limited here. To stay inside a shorter request or job deadline, wrap the work in
asyncio.timeout(remaining). That covers the pool, the connection and the statement, and it takes
effect at once, even when the server is frozen.
"""

import asyncio
from collections.abc import Coroutine
from contextlib import suppress
from typing import Any

import psycopg
from psycopg import generators, waiting
from psycopg.abc import PQGen
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

URL = "postgresql+psycopg://"

# Seconds, from DATABASE_SCHEMA section 5.
CONNECT, POOL, LOCK, STATEMENT = 5, 5, 3, 10
# PostgreSQL ends a statement itself and gives the clearer error, so it goes first.
ANSWER = STATEMENT + 1

_cancels: set[asyncio.Task[None]] = set()


def _in_background(work: Coroutine[Any, Any, None]) -> None:
    async def quiet() -> None:
        with suppress(psycopg.Error, OSError):
            await work

    task = asyncio.create_task(quiet())
    _cancels.add(task)  # The event loop keeps only a weak reference.
    task.add_done_callback(_cancels.discard)


class _Connection(psycopg.AsyncConnection[Any]):
    async def wait[T](
        self,
        gen: PQGen[T],
        interval: float = 0.1,
        timeout: float | None = None,  # noqa: ASYNC109 - overrides the driver
    ) -> T:
        """Every statement, commit and rollback waits here.

        psycopg waits up to 10 more seconds after a cancellation for the server to confirm it. A
        frozen server never does, so drop the connection and ask the server to stop separately.
        """
        try:
            async with asyncio.timeout(ANSWER):
                return await waiting.wait_async(
                    gen, self.pgconn.socket, interval=interval, timeout=timeout
                )
        except TimeoutError:
            self._abandon()
            raise psycopg.OperationalError("the database did not answer in time") from None
        except asyncio.CancelledError:
            self._abandon()
            raise

    def _abandon(self) -> None:
        with suppress(psycopg.Error):
            request = self.pgconn.cancel_conn()
            request.start()
            stop = generators.cancel(request)
            _in_background(waiting.wait_conn_async(stop, interval=0.1, timeout=CONNECT))
        self.pgconn.finish()


async def _connect(conninfo: str = "", **options: Any) -> _Connection:
    """One limit for the whole attempt. libpq would start again for each address of a host."""
    try:
        async with asyncio.timeout(CONNECT):
            return await _Connection.connect(conninfo, **options)
    except TimeoutError:
        raise psycopg.errors.ConnectionTimeout("the database did not accept in time") from None


def create_engine() -> AsyncEngine:
    return create_async_engine(
        URL,
        pool_pre_ping=True,
        pool_timeout=POOL,
        hide_parameters=True,
        connect_args={
            "async_creator_fn": _connect,
            "options": f"-c lock_timeout={LOCK}s -c statement_timeout={STATEMENT}s",
        },
    )


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Use one session per concurrent task. Never share one across tasks."""
    return async_sessionmaker(engine, expire_on_commit=False)
