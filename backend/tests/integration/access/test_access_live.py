"""Sign-in, credentials, ownership and limits through the real stack, as quantora_app."""

import base64
import json
import time
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, tzinfo
from itertools import islice
from secrets import token_hex
from threading import Event
from types import SimpleNamespace
from typing import Annotated, Any

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI, Path, Request
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select, text
from starlette.responses import JSONResponse

from app.contracts.common import Error, Id
from app.contracts.investigations import InvestigationCommand
from app.contracts.routes import PREFIX
from app.core import limits
from app.core.clock import instant
from app.core.errors import NotFound
from app.core.http import CurrentAccount, build_app, contract_router
from app.core.limits import connect
from app.core.settings import Settings
from app.db.engine import create_engine, session_factory
from app.db.models import Investigation, Observation
from app.modules.access import service
from app.modules.access.router import resources, router
from app.modules.access.service import digest
from tests.db.world import Row
from tests.integration.conftest import SetupRows

Reply = Any  # The test client has its own response class.
PASSWORD = "canary-password-91c4"
HASH = PasswordHasher().hash(PASSWORD)
reads = contract_router()


@reads.get("/portfolio")
async def portfolio(account: CurrentAccount, request: Request) -> JSONResponse:
    async with request.app.state.sessions() as session:
        query = select(Observation.observation_id).where(
            Observation.dataset_id == account.dataset_id, Observation.kind == "quote"
        )
        quotes = sorted(await session.scalars(query))
    return JSONResponse({"account_id": account.account_id, "quotes": quotes})


@reads.get("/investigations/{id}")
async def investigation(
    id: Annotated[Id, Path()], account: CurrentAccount, request: Request
) -> JSONResponse:
    async with request.app.state.sessions() as session:
        query = select(Investigation.investigation_id).where(
            Investigation.investigation_id == id, Investigation.account_id == account.account_id
        )
        found = await session.scalar(query)
    if found is None:
        raise NotFound
    return JSONResponse({"investigation_id": found})


@reads.post("/investigations")
async def start(
    command: InvestigationCommand, account: CurrentAccount, request: Request
) -> JSONResponse:
    await request.app.state.limits.investigation(account.principal_id)
    return JSONResponse({}, 202)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with resources(app, Settings.load()):
        states.append(app.state)
        yield


states: list[Any] = []


@pytest.fixture
def client(setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """After setup_rows, so that every connection is closed before the rows are removed."""
    # A failing test may print its key, so never use the one of this checkout.
    monkeypatch.setenv("JWT_SIGNING_KEY", token_hex(32))
    app = build_app(Settings.load().allowed_origin, [router, reads], lifespan)
    with TestClient(app, client=("10.0.0.7", 5000)) as client:
        yield client
    states.clear()


@pytest.fixture
def early_in_a_window() -> None:
    """Quotas count per minute of the clock, so do not start a count just before it turns."""
    if (left := 60 - time.time() % 60) < 20:
        time.sleep(left)


def principal(setup_rows: SetupRows, name: str = "a", *, account: bool = True, **more: Any) -> Row:
    tag = f"{name}_{setup_rows.tag}"
    own = {"principal_id": f"pr_{tag}", "login": f"{name}-{setup_rows.tag}", "password_hash": HASH}
    row = setup_rows.add("principals", **(own | more))
    if account:
        setup_rows.add("datasets", dataset_id=f"ds_{tag}", name=f"ds_{tag}")
        setup_rows.add(
            "accounts",
            account_id=f"acct_{tag}",
            principal_id=row["principal_id"],
            dataset_id=f"ds_{tag}",
        )
    return row


def api_key(setup_rows: SetupRows, owner: Row, name: str = "k", **more: Any) -> tuple[Row, str]:
    key = f"qk_{name}-{setup_rows.tag}"
    own = {"key_id": f"{name}_{setup_rows.tag}", "principal_id": owner["principal_id"]}
    return setup_rows.add("api_keys", **(own | {"digest": digest(key)} | more)), key


def counters(family: str) -> list[str]:
    """The keys of one family. Each must expire, or old counters would fill Redis for good."""
    settings = Settings.load()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    found = {key: redis.ttl(key) for key in redis.scan_iter(f"{settings.redis_prefix}q:v1:*")}
    lasting = [key for key, left in found.items() if left == -1 or left > limits.WINDOW]
    assert lasting == []
    return [key for key in found if f"q:v1:{family}" in key]


def expires_in(name: str) -> float:
    """Seconds until the login counter of this name expires."""
    settings = Settings.load()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    (key,) = redis.scan_iter(f"{settings.redis_prefix}q:v1:login:*:{digest(name)}:*")
    return float(redis.pttl(key)) / 1000


def login(client: TestClient, name: str, password: str = PASSWORD) -> Reply:
    return client.post(f"{PREFIX}/auth/token", json={"login": name, "password": password})


def read(client: TestClient, credential: str, path: str = "/portfolio") -> Reply:
    headers = (
        {"X-API-Key": credential}
        if credential.startswith("qk_")
        else {"Authorization": f"Bearer {credential}"}
    )
    return client.get(PREFIX + path, headers=headers)


def refused(reply: Reply, status: int, code: str) -> Row:
    assert reply.status_code == status, reply.text
    body = Error.model_validate_json(reply.content)
    assert (body.code, body.trace_id) == (code, reply.headers["X-Request-ID"])
    return body.model_dump(exclude={"trace_id"})


def test_login_gives_a_token_for_the_own_account_and_dataset(
    client: TestClient, setup_rows: SetupRows
) -> None:
    owner, other = principal(setup_rows), principal(setup_rows, "b")
    setup_rows.add("instruments")
    for name in ("a", "b"):
        tag = f"{name}_{setup_rows.tag}"
        setup_rows.add("observations", observation_id=f"q_{tag}", dataset_id=f"ds_{tag}")
    for name, who in (("a", owner), ("b", other)):
        reply = login(client, f"  {who['login'].upper()} ")
        assert reply.status_code == 200, reply.text
        body = reply.json()
        assert (body["token_type"], body["expires_in"]) == ("Bearer", 900)
        assert reply.headers["Cache-Control"] == "no-store"
        tag = f"{name}_{setup_rows.tag}"
        shown = read(client, body["access_token"]).json()
        assert shown == {"account_id": f"acct_{tag}", "quotes": [f"q_{tag}"]}


def test_failed_logins_look_alike(
    client: TestClient, setup_rows: SetupRows, capfd: pytest.CaptureFixture[str]
) -> None:
    owner = principal(setup_rows)
    inactive = principal(setup_rows, "b", active=False)
    answers = [
        refused(login(client, owner["login"], PASSWORD + "x"), 401, "UNAUTHENTICATED"),
        refused(login(client, inactive["login"]), 401, "UNAUTHENTICATED"),
        refused(login(client, f"nobody-{setup_rows.tag}"), 401, "UNAUTHENTICATED"),
    ]
    assert answers[0] == answers[1] == answers[2]
    logged = "".join(capfd.readouterr())
    assert "/auth/token" in logged
    assert PASSWORD not in logged and setup_rows.tag not in logged


def test_secrets_the_code_handles_reach_no_log(
    capfd: pytest.CaptureFixture[str], client: TestClient, setup_rows: SetupRows
) -> None:
    """Each value is one the code itself read. The conftest hides a printed os.environ, so
    tests/access/test_access_logs.py covers that."""
    owner = principal(setup_rows)
    _, key = api_key(setup_rows, owner)
    token = login(client, owner["login"]).json()["access_token"]
    for good in (token, key):
        assert read(client, good).status_code == 200
    for bad in (token + "x", key + "x", signed(owner, ver=owner["token_version"] + 1)):
        refused(read(client, bad), 401, "UNAUTHENTICATED")
    logged = "".join(capfd.readouterr())
    assert logged.count("/api/v1/portfolio") == 5
    handled = {
        "token": token,
        "key": key,
        "key digest": digest(key),
        "password": PASSWORD,
        "password hash": HASH,
        "signing key": Settings.load().jwt_signing_key,
        "login": owner["login"],
    }
    leaked = [name for name, value in handled.items() if value in logged]
    assert leaked == []


def signed(owner: Row, key: str | None = None, algorithm: str = "HS256", **change: Any) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": "quantora",
        "aud": "quantora-api",
        "sub": owner["principal_id"],
        "ver": owner["token_version"],
        "iat": now,
        "exp": now + timedelta(minutes=5),
    } | change
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key or Settings.load().jwt_signing_key, algorithm)


def test_only_a_valid_token_is_accepted(client: TestClient, setup_rows: SetupRows) -> None:
    owner = principal(setup_rows)
    good = signed(owner)
    _, key = api_key(setup_rows, owner)
    assert read(client, good).status_code == 200
    head, body, signature = good.split(".")
    unsigned = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    past = datetime.now(UTC) - timedelta(seconds=1)
    for bad in [
        signed(owner, exp=past),
        signed(owner, exp=None),
        signed(owner, ver=None),
        signed(owner, aud="other"),
        signed(owner, iss="other"),
        signed(owner, algorithm="HS512"),
        signed(owner, key="cd" * 32),
        signed(owner, sub="pr_unknown"),
        signed(owner, ver=owner["token_version"] + 1),
        signed(owner, ver=owner["token_version"] - 1),
        signed(owner, ver=str(owner["token_version"])),
        f"{unsigned}.{body}.",
        f"{head}.{body}.{signature[:-4]}AAAA",
        "not-a-token",
    ]:
        refused(read(client, bad), 401, "UNAUTHENTICATED")
    setup_rows.update("principals", owner, token_version=owner["token_version"] + 1)
    refused(read(client, good), 401, "UNAUTHENTICATED")
    assert read(client, signed(owner, ver=owner["token_version"] + 1)).status_code == 200
    # A new password ends tokens. A key has its own revocation.
    assert read(client, key).status_code == 200


def test_credentials_end_at_the_exact_instant(
    client: TestClient, setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, end = principal(setup_rows), datetime.now(UTC).replace(microsecond=0)
    end += timedelta(minutes=5)
    _, key = api_key(setup_rows, owner, expires_at=end)
    token = signed(owner, exp=end)

    class Clock(datetime):
        current = end

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return cls.current

    monkeypatch.setattr("jwt.api_jwt.datetime", Clock)
    monkeypatch.setattr(service, "now", Clock.now)
    for moment, status in ((end - timedelta(microseconds=1), 200), (end, 401)):
        Clock.current = moment
        assert [read(client, c).status_code for c in (token, key)] == [status] * 2, moment


def test_a_new_token_lives_fifteen_minutes(client: TestClient, setup_rows: SetupRows) -> None:
    owner = principal(setup_rows)
    token = login(client, owner["login"]).json()["access_token"]
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 900
    assert (claims["sub"], claims["ver"]) == (owner["principal_id"], owner["token_version"])


def test_an_inactive_principal_loses_token_and_key(
    client: TestClient, setup_rows: SetupRows
) -> None:
    owner = principal(setup_rows)
    _, key = api_key(setup_rows, owner)
    assert read(client, key).status_code == 200
    token = login(client, owner["login"]).json()["access_token"]
    assert read(client, token).status_code == 200
    setup_rows.update("principals", owner, active=False)
    refused(read(client, key), 401, "UNAUTHENTICATED")
    refused(read(client, token), 401, "UNAUTHENTICATED")
    refused(login(client, owner["login"]), 401, "UNAUTHENTICATED")


def test_api_keys(client: TestClient, setup_rows: SetupRows) -> None:
    owner, now = principal(setup_rows), datetime.now(UTC)
    row, key = api_key(setup_rows, owner, expires_at=now + timedelta(minutes=5))
    _, spare = api_key(setup_rows, owner, "spare")
    assert read(client, key).json()["account_id"] == f"acct_a_{setup_rows.tag}"
    # Revocation is a decision, not a time, so a later instant counts too.
    for moment in (now, now + timedelta(days=1)):
        setup_rows.update("api_keys", row, revoked_at=moment)
        refused(read(client, key), 401, "UNAUTHENTICATED")
    # Only that key ends.
    assert read(client, spare).status_code == 200
    assert read(client, signed(owner)).status_code == 200
    _, expired = api_key(setup_rows, owner, "old", expires_at=now - timedelta(seconds=1))
    refused(read(client, expired), 401, "UNAUTHENTICATED")
    refused(read(client, "qk_unknown"), 401, "UNAUTHENTICATED")
    # The stored digest is not a credential.
    refused(read(client, "qk_" + row["digest"]), 401, "UNAUTHENTICATED")
    _, narrow = api_key(setup_rows, owner, "narrow", scopes=["rules:write"])
    refused(read(client, narrow), 403, "FORBIDDEN")


def test_scope_role_and_account_refusals_are_identical(
    client: TestClient, setup_rows: SetupRows
) -> None:
    reviewer = principal(setup_rows, "r", account=False, role="reviewer")
    lonely = principal(setup_rows, "n", account=False)
    # A key cannot lift its principal above the role. This one has an account, so only the role
    # can refuse it.
    owner = principal(setup_rows, "o", role="reviewer")
    _, raised = api_key(setup_rows, owner, "raised", scopes=["portfolio:read"])
    answers = [
        refused(read(client, credential), 403, "FORBIDDEN")
        for credential in (raised, signed(reviewer), signed(lonely))
    ]
    assert answers[0] == answers[1] == answers[2]


def test_a_key_opens_only_its_own_scopes(client: TestClient, setup_rows: SetupRows) -> None:
    owner = principal(setup_rows)
    headers = {"Authorization": f"Bearer {signed(owner)}"}
    command = {"question": "Why?"}

    def opened(headers: dict[str, str]) -> list[int]:
        return [
            client.get(f"{PREFIX}/portfolio", headers=headers).status_code,
            client.get(f"{PREFIX}/investigations/none", headers=headers).status_code,
            client.post(f"{PREFIX}/investigations", json=command, headers=headers).status_code,
        ]

    assert opened(headers) == [200, 404, 202]
    for name, scopes, expected in (
        ("one", ["portfolio:read"], [200, 403, 403]),
        ("two", ["investigations:read"], [403, 404, 403]),
        ("three", ["investigations:run"], [403, 403, 202]),
        ("four", ["portfolio:read", "investigations:run"], [200, 403, 202]),
        # A learner has no diagnostics, and asking for them takes nothing else away.
        ("five", ["diagnostics:read", "portfolio:read"], [200, 403, 403]),
        ("six", ["diagnostics:read"], [403, 403, 403]),
    ):
        _, key = api_key(setup_rows, owner, name, scopes=scopes)
        assert opened({"X-API-Key": key}) == expected, name


def test_foreign_and_unknown_objects_are_the_same(
    client: TestClient, setup_rows: SetupRows
) -> None:
    owner, other = principal(setup_rows), principal(setup_rows, "b")
    tag = f"a_{setup_rows.tag}"
    own = {"account_id": f"acct_{tag}"}
    setup_rows.add("threads", **own)
    job = setup_rows.add("investigations", **own, dataset_id=f"ds_{tag}")["investigation_id"]
    assert read(client, signed(owner), f"/investigations/{job}").status_code == 200
    answers = [
        refused(read(client, signed(other), f"/investigations/{name}"), 404, "NOT_FOUND")
        for name in (job, "inv_unknown", "a%20b", "%00")
    ]
    assert all(answer == answers[0] for answer in answers)


def test_sixth_login_waits_and_nobody_else_does(
    client: TestClient,
    setup_rows: SetupRows,
    early_in_a_window: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, other = principal(setup_rows), principal(setup_rows, "b")
    inactive = principal(setup_rows, "c", active=False)
    (state,) = states
    real = state.authenticator._verify
    checked = []

    def verify(stored: str, password: str) -> bool:
        checked.append(1)
        return bool(real(stored, password))

    monkeypatch.setattr(state.authenticator, "_verify", verify)
    for name in (owner["login"], inactive["login"], f"nobody-{setup_rows.tag}"):
        for attempt in range(5):
            spelling = name.upper() if attempt % 2 else f" {name}"
            refused(login(client, spelling, "wrong"), 401, "UNAUTHENTICATED")
            assert len(checked) == attempt + 1  # Every login name costs one hash.
        # Even the right password, and the same for a login that does not exist.
        reply = login(client, name)
        refused(reply, 429, "RATE_LIMITED")
        assert 1 <= int(reply.headers["Retry-After"]) <= 60
        assert len(checked) == 5  # The refused attempt cost no password hash.
        checked.clear()
    # A key holds the digest of the stored spelling and never the name.
    keys = " ".join(counters("login:"))
    assert digest(owner["login"]) in keys
    assert setup_rows.tag not in keys.lower()
    assert login(client, other["login"]).status_code == 200
    # The next minute starts at zero.
    monkeypatch.setattr(limits, "time", SimpleNamespace(time=lambda: time.time() + 60))
    assert login(client, owner["login"]).status_code == 200


def test_a_login_counter_lasts_its_whole_window(
    client: TestClient, setup_rows: SetupRows, early_in_a_window: None
) -> None:
    name = f"nobody-{setup_rows.tag}"
    for _ in range(2):
        before = time.monotonic()
        refused(login(client, name, "wrong"), 401, "UNAUTHENTICATED")
        # A counter gone before its minute ends would allow more attempts. The time that passed is
        # measured, so a slow computer cannot fail this.
        assert expires_in(name) + time.monotonic() - before >= limits.WINDOW


def test_a_forwarded_address_changes_nothing(
    client: TestClient, setup_rows: SetupRows, early_in_a_window: None
) -> None:
    body = {"login": f"nobody-{setup_rows.tag}", "password": "wrong"}
    statuses = [
        client.post(
            f"{PREFIX}/auth/token",
            json=body,
            headers={"X-Forwarded-For": f"9.9.9.{n}", "Forwarded": f"for=9.9.9.{n}"},
        ).status_code
        for n in range(6)
    ]
    assert statuses == [401] * 5 + [429]


def test_eleventh_investigation_waits(
    client: TestClient, setup_rows: SetupRows, early_in_a_window: None
) -> None:
    owner, other = principal(setup_rows), principal(setup_rows, "b")
    headers = {"Authorization": f"Bearer {signed(owner)}"}
    _, key = api_key(setup_rows, owner, scopes=["investigations:run"])

    def ask(body: Row) -> Reply:
        return client.post(f"{PREFIX}/investigations", json=body, headers=headers)

    # HEAD never counts, and an invalid command is refused before it is counted.
    path = f"{PREFIX}/investigations"
    assert {client.head(path, headers=headers).status_code for _ in range(12)} == {405}
    assert {ask({"question": ""}).status_code for _ in range(12)} == {422}
    # A token and a key of one principal share the count.
    for n in range(10):
        used = headers if n % 2 else {"X-API-Key": key}
        assert client.post(path, json={"question": "Why?"}, headers=used).status_code == 202
    for used in (headers, {"X-API-Key": key}):
        reply = client.post(path, json={"question": "Why?"}, headers=used)
        refused(reply, 429, "RATE_LIMITED")
        assert int(reply.headers["Retry-After"]) >= 1
    assert any(owner["principal_id"] in name for name in counters("limit:"))
    headers = {"Authorization": f"Bearer {signed(other)}"}
    assert ask({"question": "Why?"}).status_code == 202


def test_simultaneous_hashes_are_bounded_and_others_still_served(
    client: TestClient, setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = principal(setup_rows)
    (state,) = states
    real = state.authenticator._verify
    running, most, release = [], [], Event()

    def held(stored: str, password: str) -> bool:
        running.append(1)
        most.append(len(running))
        release.wait(30)
        running.pop()
        return bool(real(stored, password))

    monkeypatch.setattr(state.authenticator, "_verify", held)
    with ThreadPoolExecutor(12) as pool:
        try:
            flood = [pool.submit(login, client, f"n{n}-{setup_rows.tag}") for n in range(12)]
            busy = [job.result() for job in islice(as_completed(flood, timeout=20), 10)]
            # Both places are still taken, and a request without a password is served.
            assert read(client, signed(owner)).status_code == 200
            assert len(running) == 2
        finally:
            release.set()
        statuses = Counter(job.result(timeout=30).status_code for job in flood)
    for reply in busy:
        refused(reply, 503, "UNAVAILABLE")
        assert reply.headers["Retry-After"] == "1"
    assert statuses == {503: 10, 401: 2}
    assert max(most) == 2
    # The flood leaves nothing behind.
    assert login(client, owner["login"]).status_code == 200


def test_redis_full_or_down_never_lifts_a_limit(
    client: TestClient, setup_rows: SetupRows, early_in_a_window: None
) -> None:
    owner = principal(setup_rows)
    _, key = api_key(setup_rows, owner, scopes=["investigations:run"])
    redis = Redis.from_url(Settings.load().redis_url)

    def start_refused() -> None:
        for headers in ({"X-API-Key": key}, {"Authorization": f"Bearer {signed(owner)}"}):
            reply = client.post(
                f"{PREFIX}/investigations", json={"question": "Why?"}, headers=headers
            )
            refused(reply, 503, "UNAVAILABLE")

    health = f"{PREFIX}/health"
    assert client.get(health).json() == {"status": "ready"}
    for _ in range(5):
        refused(login(client, owner["login"], "wrong"), 401, "UNAUTHENTICATED")
    redis.config_set("maxmemory", 1)
    try:
        assert redis.ping()
        refused(login(client, owner["login"]), 503, "UNAVAILABLE")
        refused(client.get(health), 503, "UNAVAILABLE")
        start_refused()
        # Reads need no quota and still work.
        assert read(client, signed(owner)).status_code == 200
    finally:
        redis.config_set("maxmemory", 256 * 1024 * 1024)
    refused(login(client, owner["login"]), 429, "RATE_LIMITED")
    (state,) = states
    working, state.limits.redis = state.limits.redis, connect("redis://127.0.0.1:1/0")
    try:
        refused(login(client, owner["login"]), 503, "UNAVAILABLE")
        refused(client.get(health), 503, "UNAVAILABLE")
        start_refused()
    finally:
        state.limits.redis = working
    assert client.head(health).status_code == 200


def test_database_failure_is_never_a_bad_credential(
    client: TestClient, setup_rows: SetupRows, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = principal(setup_rows)
    _, key = api_key(setup_rows, owner)
    (state,) = states
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "1")  # Read when a connection opens, so use a new pool.
    broken = session_factory(create_engine())
    monkeypatch.setattr(state, "sessions", broken)
    monkeypatch.setattr(state.authenticator, "sessions", broken)
    for credential in (key, "qk_unknown", signed(owner)):
        refused(read(client, credential), 503, "UNAVAILABLE")
    refused(login(client, owner["login"]), 503, "UNAVAILABLE")
    refused(client.get(f"{PREFIX}/health"), 503, "UNAVAILABLE")
    # Refused without a database read.
    expired = signed(owner, exp=datetime.now(UTC) - timedelta(seconds=1))
    for credential in (expired, signed(owner, key="cd" * 32), "not-a-token"):
        refused(read(client, credential), 401, "UNAUTHENTICATED")


def test_a_wide_offset_reaches_postgresql_as_a_datetime(client: TestClient) -> None:
    """The contract accepts offsets up to 23:59. PostgreSQL refuses the text past 15:59."""
    sent = "2026-12-15T12:00:00+23:59"

    async def ask() -> tuple[object, str]:
        engine = create_engine()
        try:
            async with engine.connect() as connection:
                stored = await connection.scalar(
                    text("SELECT CAST(:at AS timestamptz)"), {"at": instant(sent)}
                )
                try:
                    await connection.scalar(text(f"SELECT timestamptz '{sent}'"))
                except Exception as error:
                    return stored, str(getattr(getattr(error, "orig", None), "sqlstate", ""))
                return stored, "accepted"
        finally:
            await engine.dispose()

    assert client.portal is not None
    stored, state = client.portal.call(ask)
    assert stored == datetime.fromisoformat(sent)
    assert state == "22009"  # invalid_time_zone_displacement_value


def test_refused_body_reaches_no_log(client: TestClient, capfd: pytest.CaptureFixture[str]) -> None:
    canary = "canary-body-55d0"
    for body in (
        b'{"login":"' + canary.encode(),
        json.dumps({"login": canary, canary: 1}).encode(),
    ):
        reply = client.post(
            f"{PREFIX}/auth/token?{canary}=1",
            content=body,
            headers={"Content-Type": "application/json", "X-Other": canary},
        )
        refused(reply, 422, "VALIDATION_ERROR")
        assert canary not in reply.text
    reply = client.post(f"{PREFIX}/auth/token", content=canary.encode() * 5000)
    refused(reply, 413, "TOO_LARGE")
    logged = "".join(capfd.readouterr())
    assert canary not in logged
    assert logged.count("/auth/token") == 3
