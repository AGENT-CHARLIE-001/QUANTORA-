"""The suite's own guarantees: the right role and data, exact cleanup, and no silent pass."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from psycopg import errors
from sqlalchemy import Engine, func, insert, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.engine import session_factory
from app.db.models import Dataset, Observation, Principal
from app.db.seed import OBSERVATIONS
from tests.db.world import ORDERED, TABLES, rows
from tests.integration.conftest import SetupRows, tagged_rows

BACKEND = Path(__file__).resolve().parents[2]


def counts(engine: Engine) -> dict[str, int | None]:
    with engine.connect() as connection:
        return {
            name: connection.scalar(select(func.count()).select_from(TABLES[name]))
            for name in ORDERED
        }


@pytest.mark.asyncio
async def test_application_reads_the_seed_as_the_restricted_role(app_engine: AsyncEngine) -> None:
    async with session_factory(app_engine)() as session:
        assert await session.scalar(text("SELECT current_user")) == "quantora_app"
        seeded = select(func.count()).where(
            Observation.dataset_id.in_(["fixture-v1", "simulator-v1"])
        )
        assert await session.scalar(seeded) == len(OBSERVATIONS)
        with pytest.raises(ProgrammingError) as denied:
            await session.execute(insert(Dataset).values(rows("denied")["datasets"]))
        assert isinstance(denied.value.orig, errors.InsufficientPrivilege)


@pytest.mark.asyncio
async def test_application_sees_committed_setup_rows(
    app_engine: AsyncEngine, setup_rows: SetupRows
) -> None:
    owner = setup_rows.add("principals", role="reviewer")
    setup_rows.update("principals", owner, active=False)
    async with session_factory(app_engine)() as session:
        stored = await session.get_one(Principal, owner["principal_id"])
        assert (stored.role, stored.active) == ("reviewer", False)


def test_cleanup_after_an_error_removes_only_its_own_rows(setup_engine: Engine) -> None:
    with tagged_rows(setup_engine) as other:
        other.add("principals")
        before = counts(setup_engine)
        with pytest.raises(ZeroDivisionError), tagged_rows(setup_engine) as mine:
            for table in ("principals", "datasets", "instruments", "accounts"):
                mine.add(table)
            mine.add("observations", dataset_id="fixture-v1", instrument_id="sim_abc")
            many = [
                {"instrument_id": f"i{n}_{mine.tag}", "symbol": f"{n}_{mine.tag}"} for n in (1, 2)
            ]
            mine.add_many("instruments", many)
            # A row the application would write for the added account.
            with setup_engine.begin() as connection:
                connection.execute(insert(TABLES["threads"]).values(rows(mine.tag)["threads"]))
            assert counts(setup_engine) != before
            raise ZeroDivisionError
        assert counts(setup_engine) == before


def test_cleanup_gives_up_on_a_session_left_open(setup_engine: Engine) -> None:
    with tagged_rows(setup_engine) as mine:
        for table in ("principals", "datasets", "accounts"):
            mine.add(table)
        with setup_engine.connect() as left_open:
            # The server ends this session, so a cleanup without a limit fails here, not hangs.
            left_open.execute(text("SET idle_in_transaction_session_timeout = '30s'"))
            left_open.execute(insert(TABLES["threads"]).values(rows(mine.tag)["threads"]))
            with pytest.raises(OperationalError) as refused:
                mine.remove()
            assert isinstance(refused.value.orig, errors.LockNotAvailable)


def test_setup_refuses_rows_it_does_not_own(setup_rows: SetupRows) -> None:
    with pytest.raises(AssertionError, match="must contain setup_rows.tag"):
        setup_rows.add("datasets", dataset_id="other")
    with pytest.raises(AssertionError, match="only rows added here"):
        setup_rows.update("datasets", {"dataset_id": "fixture-v1"}, name="changed")
    setup_rows.add("principals")
    with pytest.raises(IntegrityError):
        setup_rows.add("principals")


CANARY = "dummy-canary-password"
OUTPUT_OPTIONS = [["-v"], ["-vv", "--tb=long", "--showlocals", "--full-trace"]]
PASSING = "def test_it(): pass"
FAILING = """
def test_it(setup_rows):
    setup_rows.add("principals")
    print("tag=" + setup_rows.tag)
    assert False, "intended"
"""


def run_child(tmp_path: Path, source: str, *options: str) -> tuple[int, str]:
    """Run one test file under this suite's conftest. The child inherits the environment, because
    an env argument would put the passwords in a printable frame."""
    file = tmp_path / "test_child.py"
    file.write_text(f"import pytest\n{source}\n")
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider"]
    command += ["-p", "tests.integration.conftest", "-c", "pyproject.toml", *options, str(file)]
    done = subprocess.run(command, cwd=BACKEND, capture_output=True, text=True, timeout=180)
    return done.returncode, done.stdout + done.stderr


INCOMPLETE = f"""
{PASSING}
@pytest.mark.skip
def test_skip(): pass
@pytest.mark.xfail
def test_xfail(): assert False
@pytest.mark.xfail
def test_xpass(): pass
"""
DESELECTED = f"""
{PASSING}
def test_broken(): assert False
"""


@pytest.mark.parametrize(
    ("source", "options", "summary", "strict"),
    [
        (INCOMPLETE, [], "1 passed, 1 skipped, 1 xfailed, 1 xpassed", "Strict run: 3 tests"),
        (DESELECTED, ["-k", "test_it"], "1 passed, 1 deselected", "Strict run: 1 tests"),
    ],
    ids=["skipped", "deselected"],
)
def test_strict_run_fails_when_a_passing_run_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    source: str,
    options: list[str],
    summary: str,
    strict: str,
) -> None:
    monkeypatch.setenv("QUANTORA_DB_TESTS_STRICT", "1")
    status, output = run_child(tmp_path, source, *options)
    assert summary in output
    assert status == 1 and strict in output


def test_unreachable_server_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "1")
    status, output = run_child(tmp_path, PASSING)
    assert status == 1 and "1 error" in output and "OperationalError" in output


def test_wrong_role_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PGUSER", "quantora_migrator")
    monkeypatch.setenv("PGPASSWORD", os.environ["QUANTORA_MIGRATOR_PASSWORD"])
    status, output = run_child(tmp_path, PASSING)
    assert status == 1 and "1 error" in output
    assert "code under test must connect as quantora_app" in output


@pytest.mark.parametrize("name", [None, "some_other_database"], ids=["unset", "wrong"])
def test_every_test_needs_the_disposable_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str | None
) -> None:
    monkeypatch.delenv("QUANTORA_DISPOSABLE_DB")
    if name:
        monkeypatch.setenv("QUANTORA_DISPOSABLE_DB", name)
    status, output = run_child(tmp_path, PASSING)
    assert status == 1 and "1 error" in output
    assert "Set QUANTORA_DISPOSABLE_DB to a throwaway" in output


@pytest.mark.parametrize("variable", ["PGPASSWORD", "QUANTORA_MIGRATOR_PASSWORD"])
def test_failed_login_never_prints_the_password(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, variable: str
) -> None:
    monkeypatch.setenv(variable, CANARY)
    status, output = run_child(tmp_path, FAILING, *OUTPUT_OPTIONS[-1])
    assert status == 1
    assert "password authentication failed for user" in output
    assert CANARY not in output


ENVIRONMENT = """
import os
def test_compare(): assert os.environ.get("NOT_SET") == "other"
def test_missing(): os.environ["NOT_SET"]
def test_local():
    everything = os.environ
    assert not everything
"""


@pytest.mark.parametrize(
    ("source", "unset", "message"),
    [
        (ENVIRONMENT, "NOT_SET", "3 failed"),
        # CBRCI-F1 appeared with the variable unset. A wrong value did not show it.
        (FAILING, "QUANTORA_DISPOSABLE_DB", "Set QUANTORA_DISPOSABLE_DB to a throwaway"),
    ],
    ids=["test", "fixture"],
)
@pytest.mark.parametrize("options", OUTPUT_OPTIONS, ids=" ".join)
def test_failure_that_involves_the_environment_never_prints_it(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    source: str,
    unset: str,
    message: str,
    options: list[str],
) -> None:
    monkeypatch.setenv("JWT_SIGNING_KEY", CANARY)
    monkeypatch.setenv("AAA_SECRET", CANARY)  # Sorted or not, long output is not cut before it.
    monkeypatch.delenv(unset, raising=False)
    status, output = run_child(tmp_path, source, *options)
    # The child must sign in, so the two passwords are the real ones. Name a leak, never show it.
    names = ("PGPASSWORD", "QUANTORA_MIGRATOR_PASSWORD", "JWT_SIGNING_KEY", "AAA_SECRET")
    leaked = [name for name in names if os.environ[name] in output]
    if leaked or status != 1 or message not in output:
        pytest.fail(f"exit {status}, printed the value of {leaked}", pytrace=False)


def test_failing_test_leaves_no_rows(setup_engine: Engine, tmp_path: Path) -> None:
    before = counts(setup_engine)
    status, output = run_child(tmp_path, FAILING)
    assert status == 1 and "1 failed" in output and "error" not in output.splitlines()[-1]
    assert re.search(r"tag=[0-9a-f]{12}", output)
    assert counts(setup_engine) == before
