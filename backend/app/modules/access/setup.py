"""Local credentials. Run with the migration role, because the application can only read them.

docker compose run --rm migrate python -m app.modules.access.setup password demo-learner
docker compose run --rm migrate python -m app.modules.access.setup password reviewer
docker compose run --rm migrate python -m app.modules.access.setup key demo-learner portfolio:read
docker compose run --rm migrate python -m app.modules.access.setup revoke key_...

Each secret is generated here, shown once and stored only as a hash. A new password also ends every
token of that login.
"""

import argparse
import secrets
from typing import get_args

from argon2 import PasswordHasher
from sqlalchemy import Connection, create_engine, func, insert, select, update

from app.contracts.common import Scope
from app.db.engine import URL
from app.db.models import ApiKey, Principal
from app.modules.access.service import KEY_PREFIX, ROLE_SCOPES, digest, normalise

REVIEWER = "reviewer"


def set_password(connection: Connection, login: str) -> str:
    """The seed creates the learners. The reviewer has no account and is created here."""
    login, password = normalise(login), secrets.token_urlsafe(24)
    hashed = PasswordHasher().hash(password)
    changed = connection.execute(
        update(Principal)
        .where(Principal.login == login)
        .values(password_hash=hashed, token_version=Principal.token_version + 1)
    )
    if changed.rowcount == 0:
        if login != REVIEWER:
            raise SystemExit("unknown login. Run python -m app.db.seed first")
        connection.execute(
            insert(Principal).values(
                principal_id=REVIEWER,
                login=REVIEWER,
                password_hash=hashed,
                role="reviewer",
                active=True,
                token_version=1,
            )
        )
    return password


def issue_key(connection: Connection, login: str, scopes: list[str]) -> tuple[str, str]:
    owner = connection.execute(
        select(Principal.principal_id, Principal.role).where(Principal.login == normalise(login))
    ).first()
    if owner is None:
        raise SystemExit("unknown login")
    if not scopes or not set(scopes) <= ROLE_SCOPES[owner.role]:
        raise SystemExit(f"choose from: {' '.join(sorted(ROLE_SCOPES[owner.role]))}")
    key_id, key = f"key_{secrets.token_hex(8)}", KEY_PREFIX + secrets.token_urlsafe(32)
    connection.execute(
        insert(ApiKey).values(
            key_id=key_id,
            principal_id=owner.principal_id,
            digest=digest(key),
            scopes=sorted(set(scopes)),
        )
    )
    return key_id, key


def revoke_key(connection: Connection, key_id: str) -> None:
    changed = connection.execute(
        update(ApiKey)
        .where(ApiKey.key_id == key_id, ApiKey.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    if changed.rowcount == 0:
        raise SystemExit("no active key with this ID")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or revoke local credentials.")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("password").add_argument("login")
    key = actions.add_parser("key")
    key.add_argument("login")
    key.add_argument("scopes", nargs="+", choices=get_args(Scope), metavar="scope")
    actions.add_parser("revoke").add_argument("key_id")
    chosen = parser.parse_args()
    engine = create_engine(URL, hide_parameters=True)
    with engine.begin() as connection:
        if chosen.action == "password":
            shown = f"password: {set_password(connection, chosen.login)}"
        elif chosen.action == "key":
            shown = "key ID: {}\nkey: {}".format(
                *issue_key(connection, chosen.login, chosen.scopes)
            )
        else:
            revoke_key(connection, chosen.key_id)
            shown = "revoked"
    engine.dispose()
    print(shown)  # Only after the commit, so that a shown secret always works.


if __name__ == "__main__":
    main()
