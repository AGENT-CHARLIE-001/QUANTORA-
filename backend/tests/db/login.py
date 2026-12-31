"""Sign in as quantora_app without the password ever becoming a printable value."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import NullPool

from app.db.engine import URL


@contextmanager
def app_login(directory: Path) -> Iterator[Engine]:
    """Use a private libpq service file, which outranks the PG* environment.

    pytest prints the arguments and locals of failing frames, so the password must never be a
    Python argument or variable. libpq reads the file itself.
    """
    # libpq drops white space at the end of a line, and an encoding error would print the value.
    if (
        not os.environ["QUANTORA_APP_PASSWORD"].isprintable()
        or os.environ["QUANTORA_APP_PASSWORD"][-1:].isspace()
    ):
        pytest.fail(
            "QUANTORA_APP_PASSWORD has a character that cannot be printed, or ends in a space."
            " Set another password. Its value is not shown",
            pytrace=False,
        )
    service = directory / "pg_service.conf"
    service.touch(mode=0o600)
    options = {"service": "quantora_app", "connect_timeout": 10}
    engine = create_engine(URL, poolclass=NullPool, connect_args=options)
    try:
        with service.open("w", encoding="utf-8") as file:
            file.write("[quantora_app]\nuser=quantora_app\npassword=")
            file.write(os.environ["QUANTORA_APP_PASSWORD"] + "\n")
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("PGSERVICEFILE", str(service))
            with engine.connect():  # Fail once here instead of inside every test.
                pass
            yield engine
    finally:
        service.unlink()
