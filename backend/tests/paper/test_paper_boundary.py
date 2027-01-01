"""The six handlers behind the shared boundary, without a database."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, get_args

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.contracts.common import MAX_JSON_BYTES, Scope
from app.contracts.routes import PREFIX
from app.core.errors import Unauthenticated
from app.core.http import Caller, build_app
from app.modules.paper.router import router

EVERY = frozenset(get_args(Scope))
OWNER = Caller("pr_a", "learner", EVERY, "acct_a", "ds_a", datetime.now(UTC))
CONFIG = {
    "max_risk": "1000.00",
    "max_projected_daily_loss": "3000.00",
    "max_entries": 5,
    "max_exposure_pct": "25.00",
    "earliest_entry_ist": "09:30",
    "require_above_sma20": False,
}
WHEN = "2026-12-15T15:30:00+05:30"
ENTRY = {
    "instrument_id": "ins",
    "segment": "intraday",
    "side": "buy",
    "quantity": 1,
    "stop": "1.00",
}
EXIT = {k: v for k, v in ENTRY.items() if k != "stop"} | {"side": "sell", "trade_id": "trd"}
RULE = {"expected_version": 1, "effective_at": WHEN, "config": CONFIG}
ORDER = {"preview_id": "pv", "confirmed": True}
MOVE = {"expected_revision": 1, "to": WHEN}
ROUTES: dict[tuple[str, str], tuple[str, Any]] = {
    ("GET", "/portfolio"): ("portfolio:read", None),
    ("GET", "/trades"): ("portfolio:read", None),
    ("POST", "/rules"): ("rules:write", RULE),
    ("POST", "/paper/previews"): ("paper:preview", ENTRY),
    ("POST", "/paper/orders"): ("paper:confirm", ORDER),
    ("POST", "/paper/advance"): ("paper:advance", MOVE),
}
WRITES = [path for method, path in ROUTES if method == "POST"]


class Store:
    async def authenticate(self, bearer: str | None, api_key: str | None) -> Caller:
        if api_key is None or not api_key.startswith("qk_"):
            raise Unauthenticated(reason="key")
        name = api_key.removeprefix("qk_")
        if name == "lonely":
            return replace(OWNER, account_id=None, dataset_id=None, replay_at=None)
        return replace(OWNER, scopes=EVERY - {name})


class Down:
    """Each handler reaches the database once, and that read fails."""

    def __init__(self) -> None:
        self.used = 0

    def begin(self) -> Any:
        self.used += 1
        raise OperationalError("SELECT canary", {"value": "canary"}, Exception("canary"))


@pytest.fixture
def down() -> Down:
    return Down()


@pytest.fixture
def client(down: Down) -> Iterator[TestClient]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.authenticator, app.state.sessions = Store(), down
        yield

    with TestClient(build_app("http://127.0.0.1:5173", [router], lifespan)) as client:
        yield client


def call(client: TestClient, method: str, path: str, who: str = "all", **more: Any) -> Any:
    headers = {"X-API-Key": f"qk_{who}", "Idempotency-Key": "k" * 16} | more.pop("headers", {})
    headers = {name: value for name, value in headers.items() if value is not None}
    return client.request(method, PREFIX + path, headers=headers, **more)


def test_the_router_serves_exactly_these_operations() -> None:
    found = {(sorted(r.methods)[0], r.path.removeprefix(PREFIX)) for r in router.routes}  # type: ignore[attr-defined]
    assert found == set(ROUTES)


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_answers_come_in_the_documented_order(
    client: TestClient, down: Down, method: str, path: str
) -> None:
    """Every earlier refusal hides the later ones, and only a valid request opens a transaction."""
    scope, body = ROUTES[method, path]
    huge = b" " * (MAX_JSON_BYTES + 1)
    bad: dict[str, Any] = {"content": huge} if method == "POST" else {"params": {"x": "1"}}
    wrong = {"X-API-Key": "wrong"}
    assert call(client, method, path, headers=wrong, **bad).status_code == 401
    missing = call(client, method, path, scope, **bad)
    lonely = call(client, method, path, "lonely", **bad)
    for reply in (missing, lonely):
        assert (reply.status_code, reply.json()["code"]) == (403, "FORBIDDEN")
    if method == "POST":
        assert call(client, method, path, **bad).status_code == 413
        assert call(client, method, path, json=body | {"account_id": "x"}).status_code == 422
    else:
        assert call(client, method, path, **bad).status_code == 422
    assert down.used == 0
    reply = call(client, method, path, json=body)
    assert (reply.status_code, reply.json()["code"], down.used) == (503, "UNAVAILABLE", 1)


@pytest.mark.parametrize("path", ["/paper/orders", "/paper/advance"])
@pytest.mark.parametrize("key", [None, "", "k" * 15, "k" * 129, "k" * 15 + " "])
def test_a_usable_key_is_required(
    client: TestClient, down: Down, path: str, key: str | None
) -> None:
    body = ROUTES["POST", path][1]
    reply = call(client, "POST", path, json=body, headers={"Idempotency-Key": key})
    assert (reply.status_code, down.used) == (422, 0)
    assert reply.json()["fields"][0]["path"] == "Idempotency-Key"


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/paper/previews", ENTRY | {"quantity": 0}, "quantity"),
        ("/paper/previews", ENTRY | {"quantity": 1.0}, "quantity"),
        ("/paper/previews", ENTRY | {"quantity": 2**53}, "quantity"),
        ("/paper/previews", ENTRY | {"stop": "0"}, "stop"),
        ("/paper/previews", ENTRY | {"stop": 1}, "stop"),
        ("/paper/previews", ENTRY | {"side": "short"}, "body"),
        ("/paper/previews", ENTRY | {"price": "1.00"}, "body"),
        ("/paper/previews", ENTRY | {"instrument_id": "a\x00b"}, "instrument_id"),
        ("/paper/previews", {k: v for k, v in ENTRY.items() if k != "stop"}, "stop"),
        ("/paper/previews", EXIT | {"stop": "1.00"}, "body"),
        ("/paper/previews", EXIT | {"trade_id": "a\x00"}, "trade_id"),
        ("/paper/orders", ORDER | {"confirmed": False}, "confirmed"),
        ("/paper/orders", {"preview_id": "pv"}, "confirmed"),
        ("/paper/orders", ORDER | {"preview_id": "\x00"}, "preview_id"),
        ("/paper/advance", MOVE | {"to": "2026-12-15T15:30:00"}, "to"),
        ("/paper/advance", MOVE | {"to": "0001-01-01T00:00:00+05:30"}, "to"),
        ("/paper/advance", MOVE | {"to": "9999-12-31T18:30:00Z"}, "to"),
        ("/paper/advance", MOVE | {"expected_revision": 0}, "expected_revision"),
        ("/rules", RULE | {"effective_at": "2026-02-30T00:00:00Z"}, "effective_at"),
        ("/rules", RULE | {"expected_version": "1"}, "expected_version"),
    ],
)
def test_malformed_commands_never_reach_the_database(
    client: TestClient, down: Down, path: str, body: Any, field: str
) -> None:
    reply = call(client, "POST", path, json=body)
    assert (reply.status_code, down.used) == (422, 0), reply.text
    assert field in [issue["path"] for issue in reply.json()["fields"]]


def test_a_failed_read_is_logged_without_its_text(
    client: TestClient, capfd: pytest.CaptureFixture[str]
) -> None:
    replies = [call(client, m, p, json=body) for (m, p), (_, body) in ROUTES.items()]
    logged = "".join(capfd.readouterr())
    assert logged.count("OperationalError") <= len(ROUTES) and "request" in logged
    assert "canary" not in logged + "".join(reply.text for reply in replies)
