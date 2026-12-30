"""The service file is private, short-lived and leaves the environment as it was.

Never assert on os.environ itself. A failing test would print all of it, passwords included.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from tests.db.login import app_login

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("earlier", [None, "/earlier/pg_service.conf"])
def test_service_file_is_private_and_removed(
    app_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, earlier: str | None
) -> None:
    if earlier is None:
        monkeypatch.delenv("PGSERVICEFILE", raising=False)
    else:
        monkeypatch.setenv("PGSERVICEFILE", earlier)
    with app_login(tmp_path) as engine:
        (service,) = tmp_path.iterdir()
        named = os.environ["PGSERVICEFILE"]
        assert named == str(service)
        if os.name == "posix":
            assert service.stat().st_mode & 0o777 == 0o600
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT current_user")) == "quantora_app"
    assert list(tmp_path.iterdir()) == []
    after = os.environ.get("PGSERVICEFILE")
    assert after == earlier


def test_service_file_is_removed_after_a_refused_login(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PGSERVICEFILE", raising=False)
    monkeypatch.setenv("QUANTORA_APP_PASSWORD", "dummy canary é")  # Valid, and not the password.
    with (
        pytest.raises(OperationalError, match="password authentication failed"),
        app_login(tmp_path),
    ):
        pass
    assert list(tmp_path.iterdir()) == []
    after = os.environ.get("PGSERVICEFILE")
    assert after is None


@pytest.mark.parametrize("ending", ["\udcff", "\n", "\t", " ", "\nuser=quantora_migrator"])
def test_unusable_password_is_refused_before_a_file_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    monkeypatch.setenv("QUANTORA_APP_PASSWORD", "dummy-canary-password" + ending)
    with pytest.raises(pytest.fail.Exception, match="Its value is not shown") as refused:
        with app_login(tmp_path):
            pass
    assert "dummy-canary" not in str(refused.value)
    assert list(tmp_path.iterdir()) == []


def test_unusable_password_never_reaches_the_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs one test in a child pytest with the most talkative options."""
    monkeypatch.setenv("QUANTORA_APP_PASSWORD", "dummy-canary-password\udcff")
    child = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-vv", "--tb=long"]
    child += [
        "--showlocals",
        "--full-trace",
        "tests/db/test_live.py::test_app_role_completes_a_buy",
    ]
    done = subprocess.run(
        child, cwd=BACKEND, capture_output=True, text=True, errors="replace", timeout=180
    )
    output = done.stdout + done.stderr
    assert done.returncode == 1
    assert "QUANTORA_APP_PASSWORD has a character that cannot be printed" in output
    assert "dummy-canary" not in output
    assert "Unicode" not in output
