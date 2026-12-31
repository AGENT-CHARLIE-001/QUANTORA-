"""Verify a password, a token or an API key against the active principal."""

import asyncio
import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, get_args

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr, TypeAdapter, ValidationError
from sqlalchemy import Select, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts.common import AuthHeaders, Id, Scope
from app.core.clock import now
from app.core.errors import Unauthenticated, Unavailable
from app.core.http import Caller
from app.db.models import Account, ApiKey, Principal

ALGORITHM, ISSUER, AUDIENCE = "HS256", "quantora", "quantora-api"
LIFETIME = 900
KEY_PREFIX = "qk_"
_ID = TypeAdapter[str](Id)

ROLE_SCOPES: dict[str, frozenset[str]] = {
    "learner": frozenset(get_args(Scope)) - {"diagnostics:read"},
    "reviewer": frozenset({"diagnostics:read"}),
}

# Argon2 uses 64 MiB and a full core for each check. A few at once, a short wait, then a refusal.
HASHES = 2
HASH_WAIT = 1.0


def normalise(login: str) -> str:
    """The stored form, as ck_principals_login requires."""
    return login.strip().lower()


def digest(key: str) -> str:
    """A key has 256 random bits, so a plain hash is enough and an index can find it."""
    return hashlib.sha256(key.encode()).hexdigest()


class Access:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], signing_key: str) -> None:
        self.sessions, self._key = sessions, signing_key
        self._hasher = PasswordHasher()
        # Checked for an unknown login, so that it takes as long as a wrong password.
        self._nobody = self._hasher.hash(secrets.token_urlsafe(32))
        self._threads = ThreadPoolExecutor(HASHES, thread_name_prefix="argon2")
        self._free = asyncio.Semaphore(HASHES)

    def close(self) -> None:
        self._threads.shutdown(wait=False, cancel_futures=True)

    async def _first(self, query: Select[Any]) -> Any:
        """Any failure to read is 503. It must never look like a bad credential."""
        try:
            async with self.sessions() as session:
                return (await session.execute(query)).first()
        except (SQLAlchemyError, OSError):
            raise Unavailable(reason="database") from None

    def _verify(self, stored: str, password: str) -> bool:
        try:
            return self._hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False

    async def _matches(self, stored: str, password: str) -> bool:
        try:
            await asyncio.wait_for(self._free.acquire(), HASH_WAIT)
        except TimeoutError:
            raise Unavailable(reason="busy_login", retry_after=1) from None
        work = asyncio.get_running_loop().run_in_executor(
            self._threads, self._verify, stored, password
        )
        # A thread cannot be stopped, so the place is free only when it ends, not on a disconnect.
        work.add_done_callback(lambda _: self._free.release())
        return await asyncio.shield(work)

    async def login(self, login: str, password: SecretStr) -> str:
        """A token, or the same 401 for an unknown, inactive or wrongly answered login."""
        row = await self._first(
            select(
                Principal.principal_id,
                Principal.password_hash,
                Principal.token_version,
                Principal.active,
            ).where(Principal.login == normalise(login))
        )
        stored = row.password_hash if row is not None else self._nobody
        if not await self._matches(stored, password.get_secret_value()):
            raise Unauthenticated(reason="login")
        if row is None or not row.active:
            raise Unauthenticated(reason="login")
        issued = now()
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": row.principal_id,
            "ver": row.token_version,
            "iat": issued,
            "exp": issued + timedelta(seconds=LIFETIME),
        }
        return jwt.encode(claims, self._key, ALGORITHM)

    async def authenticate(self, bearer: str | None, api_key: str | None) -> Caller:
        """Exactly one credential. Refuse what is wrong in itself before reading the database."""
        sent = {"Authorization": bearer, "X-API-Key": api_key}
        try:
            AuthHeaders.model_validate({k: v for k, v in sent.items() if v is not None})
        except ValidationError:
            raise Unauthenticated(reason="malformed_credential") from None
        if api_key is not None:
            return await self._by_key(api_key)
        assert bearer is not None
        return await self._by_token(bearer.partition(" ")[2])

    async def _by_token(self, token: str) -> Caller:
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "aud", "iss", "ver"]},
            )
            # PostgreSQL refuses some characters, which would look like an outage.
            subject = _ID.validate_python(claims["sub"])
        except (jwt.PyJWTError, ValidationError):
            raise Unauthenticated(reason="token") from None
        row = await self._first(_caller().where(Principal.principal_id == subject))
        if row is None or not row.active or row.token_version != claims["ver"]:
            raise Unauthenticated(reason="principal")
        return _as_caller(row, ROLE_SCOPES[row.role])

    async def _by_key(self, key: str) -> Caller:
        if not key.startswith(KEY_PREFIX):
            raise Unauthenticated(reason="key")
        row = await self._first(
            _caller()
            .add_columns(ApiKey.scopes, ApiKey.expires_at, ApiKey.revoked_at)
            .join(ApiKey, ApiKey.principal_id == Principal.principal_id)
            .where(ApiKey.digest == digest(key))
        )
        if (
            row is None
            or not row.active
            or row.revoked_at is not None
            or (row.expires_at is not None and row.expires_at <= now())
        ):
            raise Unauthenticated(reason="key")
        return _as_caller(row, ROLE_SCOPES[row.role] & frozenset(row.scopes))


def _caller() -> Select[Any]:
    """The principal with its one account, if any, in one read."""
    return (
        select(
            Principal.principal_id,
            Principal.role,
            Principal.active,
            Principal.token_version,
            Account.account_id,
            Account.dataset_id,
            Account.replay_at,
        )
        .select_from(Principal)
        .outerjoin(Account, Account.principal_id == Principal.principal_id)
    )


def _as_caller(row: Any, scopes: frozenset[str]) -> Caller:
    return Caller(
        principal_id=row.principal_id,
        role=row.role,
        scopes=scopes,
        account_id=row.account_id,
        dataset_id=row.dataset_id,
        replay_at=row.replay_at,
    )
