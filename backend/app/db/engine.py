"""Async engine and session factory. The caller owns disposal at shutdown.

libpq reads PGHOST, PGUSER, PGPASSWORD and PGDATABASE itself, so credentials never enter a URL
or a repr. On Windows, psycopg async needs a selector event loop.
"""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

URL = "postgresql+psycopg://"


def create_engine() -> AsyncEngine:
    return create_async_engine(URL, pool_pre_ping=True, hide_parameters=True)


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Use one session per concurrent task. Never share one across tasks."""
    return async_sessionmaker(engine, expire_on_commit=False)
