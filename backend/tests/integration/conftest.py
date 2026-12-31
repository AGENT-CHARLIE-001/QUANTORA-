"""Database tests of application code. They need a migrated, seeded, disposable database.

Code under test always signs in as quantora_app, from the PG* environment. Before the first test
the suite proves the server, that role and the seeded datasets. A failure there is an error in
every test, never a skip. Fixtures for this folder and every folder below it:

app_engine   The application's own AsyncEngine, disposed after the test. For example
             ``async with session_factory(app_engine)() as session``. Async tests need
             ``@pytest.mark.asyncio``.
setup_rows   Commits rows that quantora_app may not write, over a separate quantora_migrator
             connection, and removes them after the test, also when it fails. Never pass that
             connection to code under test.

    def test_example(setup_rows: SetupRows) -> None:
        setup_rows.add("datasets")
        quote = setup_rows.add("observations", dataset_id="fixture-v1", instrument_id="sim_abc")
        setup_rows.add_many("instruments", [{"instrument_id": f"i{n}_{setup_rows.tag}",
            "symbol": f"S{n}_{setup_rows.tag}"} for n in range(101)])
        owner = setup_rows.add("principals")
        setup_rows.update("principals", owner, active=False)

Import SetupRows from tests.integration.conftest. Columns you leave out come from
tests/db/world.py, so add parent rows first or name existing ones. Each row needs setup_rows.tag in
its primary key. Seeded rows therefore cannot be added, changed or removed here. Cleanup deletes
the rows added, plus everything belonging to an account added here, so let application code write
only for such an account. Leftover rows that still refer to a removed one make cleanup fail loudly.

QUANTORA_DISPOSABLE_DB must name the connected database for every test, and
QUANTORA_MIGRATOR_PASSWORD holds the setup password. CI also passes a random JWT_SIGNING_KEY. With
QUANTORA_DB_TESTS_STRICT set, a skipped or deselected test or an expected failure fails the run.
pytest itself fails when nothing is collected. Setup waits at most 10 seconds for a lock, so close
every session, or cleanup fails and leaves the rows.
Never put os.environ or a value read from it inside an assert.
The commands are in .github/workflows/offline.yml, step "Check private services".
"""

import os
import secrets
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import Connection, Engine, Table, delete, insert, or_, select, text, tuple_, update
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import NullPool

from app.db.engine import URL, create_engine
from app.db.models import Base, Dataset
from app.db.seed import ROWS as SEED
from tests.db.world import Row, rows

TABLES = Base.metadata.tables

# A failing test that touches os.environ would otherwise print every password in it. Copies such as
# dict(os.environ) are not covered, so never keep one in a test. For the same reason no test in this
# process can notice application code that prints os.environ: run such a test in a child process
# without this conftest, or look for a value the code read itself.
setattr(type(os.environ), "__repr__", lambda _: "environ(values hidden)")  # noqa: B010


def pytest_sessionfinish(session: pytest.Session) -> None:
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    assert isinstance(reporter, pytest.TerminalReporter)
    outcomes = ("skipped", "deselected", "xfailed", "xpassed")
    incomplete = sum(len(reporter.stats.get(outcome, [])) for outcome in outcomes)
    if incomplete and os.environ.get("QUANTORA_DB_TESTS_STRICT"):
        reporter.write_line(f"\nStrict run: {incomplete} tests skipped, deselected or xfail")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def _require_disposable(connection: Connection) -> None:
    database = connection.scalar(text("SELECT current_database()"))
    if os.environ.get("QUANTORA_DISPOSABLE_DB") != database:
        pytest.fail(
            "These tests commit rows. Set QUANTORA_DISPOSABLE_DB to a throwaway database name",
            pytrace=False,
        )


@pytest.fixture(scope="session", autouse=True)
def seeded_database_as_app() -> None:
    """Prove what every test here relies on."""
    engine = create_sync_engine(URL, poolclass=NullPool, connect_args={"connect_timeout": 10})
    with engine.connect() as connection:
        _require_disposable(connection)
        role = connection.scalar(text("SELECT current_user"))
        assert role == "quantora_app", "code under test must connect as quantora_app"
        stored = connection.execute(select(Dataset.dataset_id, Dataset.content_hash)).all()
    seeded = {row["dataset_id"]: row["content_hash"] for row in dict(SEED)[Dataset]}
    found = {key: value for key, value in stored if key in seeded}
    assert found == seeded, "run python -m app.db.seed as quantora_migrator first"


@pytest_asyncio.fixture
async def app_engine() -> AsyncIterator[AsyncEngine]:
    engine = create_engine()
    yield engine
    await engine.dispose()


@pytest.fixture(scope="session")
def setup_engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """Sign in as quantora_migrator. Use setup_rows instead of this.

    As in tests/db, a private libpq service file keeps the password out of arguments and locals,
    which pytest prints for failing frames.
    """
    if not os.environ.get("QUANTORA_MIGRATOR_PASSWORD"):
        pytest.fail("setup_rows needs QUANTORA_MIGRATOR_PASSWORD", pytrace=False)
    service = tmp_path_factory.mktemp("setup") / "pg_service.conf"
    service.touch(mode=0o600)
    options = {
        "service": "quantora_setup",
        "connect_timeout": 10,
        "options": "-c lock_timeout=10s",
    }
    engine = create_sync_engine(URL, poolclass=NullPool, connect_args=options, hide_parameters=True)
    try:
        with service.open("w") as file:
            file.write("[quantora_setup]\nuser=quantora_migrator\npassword=")
            file.write(os.environ["QUANTORA_MIGRATOR_PASSWORD"] + "\n")
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("PGSERVICEFILE", str(service))
            with engine.connect() as connection:
                _require_disposable(connection)
            yield engine
    finally:
        service.unlink()


def _key(table: Table, row: Row) -> tuple[Any, ...]:
    return tuple(row[column.name] for column in table.primary_key)


class SetupRows:
    """See the module docstring."""

    def __init__(self, engine: Engine) -> None:
        self.tag = secrets.token_hex(6)
        self._engine = engine
        self._added: dict[str, set[tuple[Any, ...]]] = {}

    def add(self, table: str, **columns: Any) -> Row:
        """Commit one row and return it."""
        return self.add_many(table, [columns])[0]

    def add_many(self, table: str, changes: Sequence[Row]) -> list[Row]:
        """Commit several rows of one table together."""
        new = [rows(self.tag)[table] | change for change in changes]
        keys = {_key(TABLES[table], row) for row in new}
        assert all(any(self.tag in str(part) for part in key) for key in keys), (
            f"every {table} primary key must contain setup_rows.tag"
        )
        with self._engine.begin() as connection:
            connection.execute(insert(TABLES[table]), new)
        self._added.setdefault(table, set()).update(keys)
        return new

    def update(self, table: str, row: Row, **columns: Any) -> None:
        """Commit a change to a row added here, for example a revoked key."""
        target = TABLES[table]
        key = _key(target, row)
        assert key in self._added.get(table, set()), "only rows added here may change"
        assert not columns.keys() & {column.name for column in target.primary_key}
        with self._engine.begin() as connection:
            connection.execute(
                update(target).where(tuple_(*target.primary_key).in_([key])).values(columns)
            )

    def remove(self) -> None:
        accounts = [key[0] for key in self._added.get("accounts", ())]
        with self._engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                mine = [tuple_(*table.primary_key).in_(list(self._added.get(table.name, ())))]
                if "account_id" in table.columns:
                    mine.append(table.columns["account_id"].in_(accounts))
                connection.execute(delete(table).where(or_(*mine)))


@contextmanager
def tagged_rows(engine: Engine) -> Iterator[SetupRows]:
    added = SetupRows(engine)
    try:
        yield added
    finally:
        added.remove()


@pytest.fixture
def setup_rows(setup_engine: Engine) -> Iterator[SetupRows]:
    with tagged_rows(setup_engine) as added:
        yield added
