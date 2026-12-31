"""Real credential checks without services. The process environment also reaches no log.

Kept outside tests/integration, whose conftest hides the text of os.environ for its whole process.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import ASGIApp

from app.contracts.routes import PREFIX
from app.core.http import build_app, contract_router
from app.core.settings import Settings
from app.modules.access.router import resources, router

CANARY = "canary-1be9"
KEY = "c0ffee42" * 8
ENVIRONMENT = {
    "ALLOWED_ORIGIN": "http://127.0.0.1:5173",
    "REDIS_URL": f"redis://:{CANARY}@127.0.0.1:1/0",
    "REDIS_PREFIX": "test:",
    "JWT_SIGNING_KEY": KEY,
    "QUANTORA_MODE": "offline_replay",
    "PGHOST": "127.0.0.1",
    "PGPORT": "1",
    "PGUSER": "quantora_app",
    "PGDATABASE": "none",
    "PGPASSWORD": CANARY,
    "UNRELATED_PASSWORD": CANARY,
}


async def portfolio() -> None:
    raise AssertionError("never reached")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with resources(app, Settings.load()):
        yield


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> ASGIApp:
    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    protected = contract_router()
    protected.add_api_route("/portfolio", portfolio)
    return build_app(ENVIRONMENT["ALLOWED_ORIGIN"], [router, protected], lifespan)


def signed(subject: str) -> str:
    now = datetime.now(UTC)
    claims = {"iss": "quantora", "aud": "quantora-api", "sub": subject, "ver": 1, "iat": now}
    return jwt.encode(claims | {"exp": now + timedelta(minutes=5)}, KEY, "HS256")


@pytest.mark.parametrize(
    ("subject", "status"),
    [("p", 503), ("p\0", 401), ("\0", 401), ("p\udcff", 401), ("", 401), ("p q", 401)],
)
def test_a_subject_that_cannot_be_stored_is_refused_before_a_query(
    app: ASGIApp, subject: str, status: int
) -> None:
    """Every query fails here with 503, so a 401 was decided without one."""
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {signed(subject)}"}
        assert client.get(f"{PREFIX}/portfolio", headers=headers).status_code == status


@pytest.mark.parametrize("login", ["a\\u0000", "\\u0000", "a\\udcff"])
def test_a_login_that_cannot_be_stored_is_refused_before_a_query(app: ASGIApp, login: str) -> None:
    with TestClient(app) as client:
        body = f'{{"login":"{login}","password":"x"}}'
        headers = {"Content-Type": "application/json"}
        reply = client.post(f"{PREFIX}/auth/token", content=body, headers=headers)
    assert reply.status_code == 422
    assert reply.json()["fields"][0]["path"] in ("login", "body")


def test_environment_reaches_no_log(app: ASGIApp, capfd: pytest.CaptureFixture[str]) -> None:
    token = signed("p")
    with TestClient(app) as c:
        replies = [
            c.post(f"{PREFIX}/auth/token", json={"login": "a", "password": CANARY}),
            c.get(f"{PREFIX}/health"),
            c.get(f"{PREFIX}/portfolio", headers={"Authorization": f"Bearer {token}"}),
            c.get(f"{PREFIX}/portfolio", headers={"X-API-Key": f"qk_{CANARY}"}),
        ]
    assert [reply.status_code for reply in replies] == [503] * 4
    logged = "".join(capfd.readouterr())
    assert logged.count('"status": 503') == 4
    shown = logged + "".join(reply.text for reply in replies)
    assert CANARY not in shown and KEY not in shown and token not in shown
