"""The local setup step, as the migration role."""

import re
import sys

import pytest
from argon2 import PasswordHasher
from sqlalchemy import Connection, Engine, select, text

from app.db.models import ApiKey, Principal
from app.modules.access import setup
from app.modules.access.service import digest
from tests.db.world import add, build, purge, rows


@pytest.fixture
def learner(conn: Connection) -> str:
    data = build(conn, "setup", ["principals"])
    return str(data["principals"]["login"])


def test_a_new_password_is_random_hashed_and_ends_old_tokens(
    conn: Connection, learner: str
) -> None:
    shown = [setup.set_password(conn, f" {learner.upper()} ") for _ in range(2)]
    row = conn.execute(select(Principal).where(Principal.login == learner)).one()
    assert len(set(shown)) == 2 and min(map(len, shown)) >= 32
    assert PasswordHasher().verify(row.password_hash, shown[1])
    assert shown[1] not in row.password_hash
    assert row.token_version == 3


def test_the_reviewer_is_created_without_an_account(conn: Connection) -> None:
    conn.execute(text("DELETE FROM principals WHERE login = 'reviewer'"))
    first = setup.set_password(conn, "reviewer")
    row = conn.execute(select(Principal).where(Principal.login == "reviewer")).one()
    assert (row.role, row.active, row.token_version) == ("reviewer", True, 1)
    assert PasswordHasher().verify(row.password_hash, first)
    assert not conn.scalar(text("SELECT count(*) FROM accounts WHERE principal_id = 'reviewer'"))
    setup.set_password(conn, "reviewer")
    with pytest.raises(SystemExit, match="unknown login"):
        setup.set_password(conn, "nobody")


def test_a_key_is_stored_as_a_digest_and_revoked_once(conn: Connection, learner: str) -> None:
    key_id, key = setup.issue_key(conn, learner, ["portfolio:read"])
    row = conn.execute(select(ApiKey).where(ApiKey.key_id == key_id)).one()
    assert (row.digest, row.scopes, row.revoked_at) == (digest(key), ["portfolio:read"], None)
    assert len(key) >= 43
    setup.revoke_key(conn, key_id)
    assert conn.scalar(select(ApiKey.revoked_at).where(ApiKey.key_id == key_id)) is not None
    with pytest.raises(SystemExit, match="no active key"):
        setup.revoke_key(conn, key_id)


@pytest.mark.parametrize("scopes", [[], ["diagnostics:read"], ["portfolio:read", "other"]])
def test_a_key_cannot_exceed_its_role(conn: Connection, learner: str, scopes: list[str]) -> None:
    with pytest.raises(SystemExit, match="choose from"):
        setup.issue_key(conn, learner, scopes)


def test_the_command_shows_a_working_password(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    principal = rows("command")["principals"]
    with engine.begin() as connection:
        add(connection, "principals", principal)
    try:
        monkeypatch.setattr(sys, "argv", ["setup", "password", principal["login"]])
        setup.main()
        shown = re.fullmatch(r"password: (\S+)\n", capsys.readouterr().out)
        assert shown is not None
        query = select(Principal.password_hash).where(Principal.login == principal["login"])
        with engine.connect() as connection:
            assert PasswordHasher().verify(connection.scalar(query) or "", shown[1])
    finally:
        with engine.begin() as connection:
            purge(
                connection,
                {"account_id": "", "dataset_id": ""} | {"principal_id": principal["principal_id"]},
            )
