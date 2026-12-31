"""Run as quantora_migrator against a migrated database.

Tests roll back, or delete only rows carrying their own random tag. Nothing is dropped unless
QUANTORA_DISPOSABLE_DB names the connected database. An unreachable server is an error, not a skip.
CI sets QUANTORA_DB_TESTS_STRICT, which turns any skip or expected failure into a failed run.
"""

import os
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine
from sqlalchemy.pool import NullPool

from app.db.engine import URL
from tests.db.login import app_login


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Show why database tests were skipped, even without -rs."""
    reasons = Counter(str(r.longrepr[2]) for r in terminalreporter.stats.get("skipped", []))
    for reason, count in reasons.items():
        terminalreporter.write_line(f"tests/db {count} skipped. {reason}")


def pytest_sessionfinish(session: pytest.Session) -> None:
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    assert isinstance(reporter, pytest.TerminalReporter)
    outcomes = ("skipped", "xfailed", "xpassed")
    incomplete = [report for name in outcomes for report in reporter.stats.get(name, [])]
    if incomplete and os.environ.get("QUANTORA_DB_TESTS_STRICT"):
        reporter.write_line(
            f"\nStrict run: {len(incomplete)} database tests skipped or expected to fail"
        )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(scope="session")
def config() -> Config:
    return Config(Path(__file__).resolve().parents[2] / "alembic.ini")


@pytest.fixture(scope="session")
def engine(config: Config) -> Iterator[Engine]:
    engine = create_engine(URL, poolclass=NullPool, connect_args={"connect_timeout": 10})
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    # get_current_head raises when the revisions have more than one head.
    assert current == ScriptDirectory.from_config(config).get_current_head(), (
        "run alembic upgrade head before tests/db"
    )
    yield engine


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture(scope="session")
def app_engine(engine: Engine, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    if not os.environ.get("QUANTORA_APP_PASSWORD"):
        pytest.skip("live denied writes need QUANTORA_APP_PASSWORD. Catalog checks still ran")
    with app_login(tmp_path_factory.mktemp("login")) as app_engine:
        yield app_engine
