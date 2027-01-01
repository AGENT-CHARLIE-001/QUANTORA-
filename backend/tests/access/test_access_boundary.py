"""The request boundary with real routing and a stub for the credential store."""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial, wraps
from typing import Annotated, Any, get_args

import pytest
from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from starlette.responses import StreamingResponse
from starlette.types import ASGIApp

from app.contracts.common import MAX_JSON_BYTES, Error, Id, Scope
from app.contracts.investigations import ClarifyCommand, InvestigationCommand
from app.contracts.market import CandlesQuery
from app.contracts.paper import Confirm, PreviewCommand
from app.contracts.portfolio import RuleCommand, TradesQuery
from app.contracts.routes import PREFIX, ROUTES
from app.core import http
from app.core.errors import NotFound, RateLimited, Unauthenticated, Unavailable
from app.core.http import Caller, CurrentAccount, build_app, contract_router
from app.db import engine

ORIGIN = "http://127.0.0.1:5173"
CANARY = "canary-7f3a"
Reply = Any  # The test client has its own response class.
EVERY = frozenset(get_args(Scope))
OWNER = Caller("learner-a", "learner", EVERY, "acct_a", "fixture-v1", datetime.now(UTC))
CALLERS = {
    "owner": OWNER,
    "no-scope": replace(OWNER, scopes=frozenset({"diagnostics:read"})),
    "no-account": replace(OWNER, account_id=None, dataset_id=None, replay_at=None),
}
ACCOUNT_ROUTES = [route for route in ROUTES if route.scope is not None]
WRITE = {"Idempotency-Key": "k" * 16}
STREAM = {"Accept": "text/event-stream"}


class Store:
    async def authenticate(self, bearer: str | None, api_key: str | None) -> Caller:
        if api_key == "down":
            raise Unavailable(reason="database")
        if api_key not in CALLERS:
            raise Unauthenticated(reason="key")
        return CALLERS[api_key]


class Handlers:
    """Every account route. Records what reached a handler."""

    def __init__(self) -> None:
        self.reached: list[str] = []
        self.failure: Exception | None = None
        self.router = contract_router()
        bodies: dict[str, type[BaseModel]] = {
            "/rules": RuleCommand,
            "/paper/previews": PreviewCommand,
            "/paper/orders": Confirm,
            "/investigations": InvestigationCommand,
            "/investigations/{id}/clarify": ClarifyCommand,
        }
        queries: dict[str, type[BaseModel]] = {
            "/trades": TradesQuery,
            "/market/candles": CandlesQuery,
        }
        for route in ACCOUNT_ROUTES:
            handler: Any = self.plain
            if "{id}" in route.path:
                handler = self.by_id
            if route.path in bodies:
                handler = self.with_body(bodies[route.path], "{id}" in route.path)
            if route.path in queries:
                handler = self.with_query(queries[route.path])
            self.router.add_api_route(route.path, handler, methods=[route.method])

    def _finish(self, request: Request) -> StreamingResponse:
        self.reached.append(f"{request.method} {request.url.path}")
        if self.failure is not None:
            raise self.failure
        return StreamingResponse(iter([b"{}"]), request.scope["route"].status_code)

    async def plain(self, request: Request, account: CurrentAccount) -> StreamingResponse:
        assert account.account_id == "acct_a"
        return self._finish(request)

    async def by_id(self, id: Annotated[Id, Path()], request: Request) -> StreamingResponse:
        return self._finish(request)

    def with_body(self, model: type[BaseModel], has_id: bool) -> Any:
        if has_id:

            async def with_id(
                id: Annotated[Id, Path()],
                command: model,  # type: ignore[valid-type]
                request: Request,
            ) -> StreamingResponse:
                return self._finish(request)

            return with_id

        async def without_id(
            command: model,  # type: ignore[valid-type]
            request: Request,
        ) -> StreamingResponse:
            return self._finish(request)

        return without_id

    def with_query(self, model: type[BaseModel]) -> Any:
        async def handler(
            query: Annotated[model, Query()],  # type: ignore[valid-type]
            request: Request,
        ) -> StreamingResponse:
            return self._finish(request)

        return handler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.authenticator = Store()
    yield


@pytest.fixture
def handlers() -> Handlers:
    return Handlers()


@pytest.fixture
def client(handlers: Handlers) -> Iterator[TestClient]:
    with TestClient(build_app(ORIGIN, [handlers.router], lifespan)) as client:
        yield client


def call(client: TestClient, method: str, path: str, who: str | None, **options: Any) -> Reply:
    headers = {"Origin": ORIGIN} | options.pop("headers", {})
    if who is not None:
        headers["X-API-Key"] = who
    reply: Reply = client.request(method, PREFIX + path, headers=headers, **options)
    return reply


def refused(reply: Reply, status: int, code: str) -> dict[str, Any]:
    """The safe envelope, readable by the browser."""
    assert reply.status_code == status, reply.text
    body: dict[str, Any] = reply.json()
    Error.model_validate_json(reply.content)
    assert body["code"] == code
    assert body["trace_id"] == reply.headers["X-Request-ID"]
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert reply.headers["Access-Control-Expose-Headers"] == "X-Request-ID, Retry-After"
    assert "Origin" in reply.headers["Vary"]
    assert "Access-Control-Allow-Credentials" not in reply.headers
    return body


def flood() -> Iterator[bytes]:
    """Streamed, so there is no Content-Length."""
    for _ in range(3):
        yield b" " * MAX_JSON_BYTES


BODIES: list[Any] = [None, b"{broken", b"[" * 5000, b" " * (MAX_JSON_BYTES + 1), flood]
IDS = ["inv_1", "%00", "a%20b"]


@pytest.mark.parametrize("route", ACCOUNT_ROUTES, ids=lambda r: f"{r.method} {r.path}")
def test_access_is_decided_before_anything_the_caller_sends(
    client: TestClient, handlers: Handlers, route: Any
) -> None:
    answers = []
    for who, status, code in [
        (None, 401, "UNAUTHENTICATED"),
        ("unknown", 401, "UNAUTHENTICATED"),
        ("down", 503, "UNAVAILABLE"),
        ("no-scope", 403, "FORBIDDEN"),
        ("no-account", 403, "FORBIDDEN"),
    ]:
        for body in BODIES if route.method == "POST" else [None]:
            for identifier in IDS if "{id}" in route.path else [""]:
                reply = call(
                    client,
                    route.method,
                    route.path.replace("{id}", identifier) + "?junk=1&junk=2",
                    who,
                    content=body() if callable(body) else body,
                    headers={"Content-Type": "application/json"},
                )
                answer = refused(reply, status, code)
                if status == 403:
                    answers.append({**answer, "trace_id": ""})
    # A missing account cannot be told from a missing scope.
    assert all(answer == answers[0] for answer in answers)
    assert handlers.reached == []


@pytest.mark.parametrize(
    "headers",
    [
        [("Authorization", "Bearer a"), ("X-API-Key", "owner")],
        [("X-API-Key", "owner"), ("X-API-Key", "owner")],
        [("Authorization", "Bearer a"), ("Authorization", "Bearer a")],
    ],
)
def test_ambiguous_credentials(client: TestClient, headers: list[tuple[str, str]]) -> None:
    reply = client.get(f"{PREFIX}/portfolio", headers=[*headers, ("Origin", ORIGIN)])
    refused(reply, 401, "UNAUTHENTICATED")


def test_owner_reaches_every_route(client: TestClient, handlers: Handlers) -> None:
    """Control for the refusals above. An ordinary Host or User-Agent header is no problem."""
    preview = {"instrument_id": "a", "segment": "intraday", "side": "buy", "quantity": 1}
    config = {
        "max_risk": "1",
        "max_projected_daily_loss": "1",
        "max_entries": 1,
        "max_exposure_pct": "1",
        "earliest_entry_ist": "09:30",
        "require_above_sma20": False,
    }
    rule = {"expected_version": 1, "effective_at": "2026-12-16T09:15:00+05:30", "config": config}
    clarify = {"expected_revision": 1, "field": "trade_id", "value": "Q-001"}
    bodies = {
        "/rules": rule,
        "/paper/previews": preview | {"stop": "1"},
        "/paper/orders": {"preview_id": "p", "confirmed": True},
        "/paper/advance": {"expected_revision": 1, "to": "2026-12-15T15:30:00+05:30"},
        "/investigations": {"question": "Why?"},
        "/investigations/{id}/clarify": clarify,
    }
    candles = "?instrument_id=a&interval=1d&from_date=2026-12-10&to_date=2026-12-15"
    for route in ACCOUNT_ROUTES:
        path = route.path.replace("{id}", "inv_1") + (candles if "candles" in route.path else "")
        options: dict[str, Any] = {"headers": WRITE | STREAM}
        if route.path in bodies:
            options["json"] = bodies[route.path]
        reply = call(client, route.method, path, "owner", **options)
        assert reply.status_code == route.status, (route.path, reply.text)
        assert reply.headers["Cache-Control"] == "no-store"
    assert len(handlers.reached) == len(ACCOUNT_ROUTES) == 13


def test_head_gets_the_same_checks_as_get(client: TestClient, handlers: Handlers) -> None:
    for route in ACCOUNT_ROUTES:
        path = route.path.replace("{id}", "inv_1")
        if route.method == "POST":
            reply = call(client, "HEAD", path, "owner")
            assert (reply.status_code, reply.content) == (405, b"")
            continue
        for who, status in [(None, 401), ("no-scope", 403), ("no-account", 403), ("down", 503)]:
            reply = call(client, "HEAD", path, who, headers=STREAM)
            assert (reply.status_code, reply.content) == (status, b"")
            assert reply.headers["X-Request-ID"].startswith("req_")
            assert reply.headers["Cache-Control"] == "no-store"
    assert handlers.reached == []
    reply = call(client, "HEAD", "/portfolio", "owner")
    assert (reply.status_code, reply.content) == (200, b"")
    handlers.failure = NotFound()
    reply = call(client, "HEAD", "/investigations/foreign", "owner")
    assert (reply.status_code, reply.content) == (404, b"")


@pytest.mark.parametrize("declared", [True, False])
def test_body_limit_is_exact(client: TestClient, handlers: Handlers, declared: bool) -> None:
    def send(size: int) -> Reply:
        body = b'{"question":"Why?"}'.ljust(size)
        content: Any = body if declared else iter([body[:100], body[100:]])
        headers = {"Content-Type": "application/json"}
        return call(client, "POST", "/investigations", "owner", content=content, headers=headers)

    assert send(MAX_JSON_BYTES).status_code == 202
    refused(send(MAX_JSON_BYTES + 1), 413, "TOO_LARGE")
    assert len(handlers.reached) == 1


INVALID: list[tuple[str, str, Any, list[tuple[str, str]]]] = [
    ("GET", "/trades?limit=1.0", None, [("limit", "invalid_type")]),
    ("GET", "/trades?limit=1_0", None, [("limit", "invalid_type")]),
    ("GET", "/trades?limit=0", None, [("limit", "out_of_range")]),
    ("GET", "/trades?limit=5&limit=5", None, [("limit", "duplicate")]),
    ("GET", f"/trades?{CANARY}=1", None, [("query", "unexpected_field")]),
    ("GET", "/trades?from_date=2026-02-30", None, [("from_date", "invalid_format")]),
    (
        "GET",
        "/trades?from_date=2026-12-02&to_date=2026-12-01",
        None,
        [("to_date", "conflict")],
    ),
    (
        "GET",
        "/market/candles?instrument_id=a&interval=5m&from_date=2026-12-10",
        None,
        [("interval", "invalid"), ("to_date", "required")],
    ),
    (
        "GET",
        "/market/candles?instrument_id=a&interval=1m&from_date=2026-12-10&to_date=2026-12-15",
        None,
        [("to_date", "out_of_range")],
    ),
    (
        "GET",
        "/market/candles?instrument_id=a&interval=1d&from_date=2026-12-16&to_date=2026-12-15",
        None,
        [("to_date", "conflict")],
    ),
    ("GET", f"/market/instruments?symbol_prefix={'x' * 33}", None, [("symbol_prefix", "too_long")]),
    ("GET", "/market/instruments?symbol_prefix=", None, [("symbol_prefix", "invalid")]),
    ("GET", "/portfolio?as_of=2026-12-15", None, [("as_of", "invalid_format")]),
    ("POST", "/investigations", b"{" + CANARY.encode(), [("body", "invalid_format")]),
    ("POST", "/investigations", b'"\xff"', [("body", "invalid_format")]),
    ("POST", "/investigations", b"", [("body", "required")]),
    ("POST", "/investigations", {"question": "a", CANARY: 1}, [("body", "unexpected_field")]),
    (
        "POST",
        "/investigations",
        {
            "workflows": ["F05"],
            "inputs": {
                "F05": {
                    "instrument_id": "a",
                    "entry": CANARY,
                    "quantity": 0,
                    "segment": "intraday",
                    "stop": "1",
                    CANARY: CANARY,
                }
            },
        },
        [
            ("inputs.F05.entry", "invalid"),
            ("inputs.F05.quantity", "positive_integer"),
            ("inputs.F05", "unexpected_field"),
        ],
    ),
    (
        "POST",
        "/investigations/inv_1/clarify",
        {"expected_revision": 1, "field": "quantity", "value": CANARY},
        [("value", "invalid_type")],
    ),
    ("POST", "/investigations/inv_1/cancel", b"{}", [("body", "unexpected_field")]),
    (
        "POST",
        "/paper/previews",
        {"side": "buy", "instrument_id": "a", "segment": CANARY, "quantity": 1.5, "stop": "1"},
        [("segment", "invalid"), ("quantity", "invalid_type")],
    ),
]


@pytest.mark.parametrize(("method", "path", "body", "expected"), INVALID)
def test_invalid_input_gives_safe_paths(
    client: TestClient,
    handlers: Handlers,
    capsys: pytest.CaptureFixture[str],
    method: str,
    path: str,
    body: Any,
    expected: list[tuple[str, str]],
) -> None:
    content = body if isinstance(body, bytes | None) else json.dumps(body)
    headers = {"Content-Type": "application/json"} if method == "POST" else {}
    reply = call(client, method, path, "owner", content=content, headers=headers)
    answer = refused(reply, 422, "VALIDATION_ERROR")
    assert {(f["path"], f["code"]) for f in answer["fields"]} == set(expected)
    captured = capsys.readouterr()
    assert CANARY not in reply.text + captured.out + captured.err
    assert handlers.reached == []


@pytest.mark.parametrize(
    ("path", "headers", "expected"),
    [
        ("/paper/orders", [], [("Idempotency-Key", "required")]),
        ("/paper/orders", [("Idempotency-Key", "short")], [("Idempotency-Key", "invalid_format")]),
        ("/paper/orders", [("Idempotency-Key", "k" * 16)] * 2, [("Idempotency-Key", "duplicate")]),
        (
            "/investigations/i/events",
            [("Accept", "text/event-stream"), ("Last-Event-ID", "1e3")],
            [("Last-Event-ID", "invalid_format")],
        ),
    ],
)
def test_header_problems(
    client: TestClient, path: str, headers: list[tuple[str, str]], expected: list[tuple[str, str]]
) -> None:
    sent = [("X-API-Key", "owner"), ("Origin", ORIGIN), *headers]
    method = "POST" if "orders" in path else "GET"
    reply = client.request(method, PREFIX + path, headers=sent)
    answer = refused(reply, 422, "VALIDATION_ERROR")
    assert [(f["path"], f["code"]) for f in answer["fields"]] == expected


def test_malformed_path_id_is_the_generic_404(client: TestClient, handlers: Handlers) -> None:
    # An invalid body is an earlier step than the ID.
    both = call(client, "POST", "/investigations/a%20b/clarify", "owner", json={})
    refused(both, 422, "VALIDATION_ERROR")
    malformed = refused(call(client, "GET", "/investigations/a%20b", "owner"), 404, "NOT_FOUND")
    handlers.failure = NotFound()
    foreign = refused(call(client, "GET", "/investigations/foreign", "owner"), 404, "NOT_FOUND")
    unknown = refused(call(client, "GET", "/nowhere", "owner"), 404, "NOT_FOUND")
    assert (
        {**malformed, "trace_id": ""} == {**foreign, "trace_id": ""} == {**unknown, "trace_id": ""}
    )


class Diagnosis:
    constraint_name = "uq_example"


class Original(Exception):
    sqlstate = "57014"
    diag = Diagnosis()


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (ValueError(CANARY), 500, "INTERNAL"),
        (OperationalError(CANARY, {"x": CANARY}, Original(CANARY)), 503, "UNAVAILABLE"),
        (TimeoutError(CANARY), 503, "UNAVAILABLE"),
        (RateLimited(retry_after=0), 429, "RATE_LIMITED"),
    ],
)
def test_a_raising_handler_stays_safe_and_readable(
    client: TestClient,
    handlers: Handlers,
    capsys: pytest.CaptureFixture[str],
    failure: Exception,
    status: int,
    code: str,
) -> None:
    failure.__cause__ = RuntimeError(CANARY)
    handlers.failure = failure
    reply = call(client, "GET", "/portfolio", "owner")
    refused(reply, status, code)
    captured = capsys.readouterr()
    logged = captured.out + captured.err
    assert CANARY not in reply.text + logged
    assert reply.headers["X-Request-ID"] in logged
    if status == 429:
        assert reply.headers["Retry-After"] == "1"
    elif status == 500:
        assert "ValueError" in logged
    elif "Operational" in type(failure).__name__:
        assert "57014" in logged and "uq_example" in logged


def test_the_deadline_lies_between_one_statement_and_the_client() -> None:
    """The client gives up after 15 s: DEFAULT_TIMEOUT_MS in frontend/src/api/client.ts."""
    assert engine.ANSWER < http.DEADLINE < http.DEADLINE + engine.CLEANUP < 15 - 1


def test_the_deadline_ends_a_handler_and_not_a_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "DEADLINE", 0.2)
    router = contract_router()

    async def late() -> None:
        await asyncio.sleep(30)

    async def stream(id: Annotated[Id, Path()]) -> StreamingResponse:
        async def events() -> AsyncIterator[str]:
            for n in range(4):
                await asyncio.sleep(0.15)
                yield f"id: {n}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    router.add_api_route("/portfolio", late)
    router.add_api_route("/investigations/{id}/events", stream)
    with TestClient(build_app(ORIGIN, [router], lifespan)) as client:
        start = time.monotonic()
        reply = call(client, "GET", "/portfolio", "owner")
        assert time.monotonic() - start < 10
        assert refused(reply, 503, "UNAVAILABLE")["retryable"] is True
        reply = call(client, "GET", "/investigations/i/events", "owner", headers=STREAM)
        assert reply.status_code == 200
        assert reply.text == "id: 0\n\nid: 1\n\nid: 2\n\nid: 3\n\n"


def test_preflight(client: TestClient) -> None:
    def ask(origin: str, method: str = "POST", headers: str = "Authorization") -> Reply:
        asked = {
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        }
        reply: Reply = client.options(f"{PREFIX}/portfolio", headers=asked)
        return reply

    good = ask(ORIGIN, headers="authorization,x-api-key,content-type,idempotency-key,last-event-id")
    assert good.status_code == 200
    assert good.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert good.headers["Access-Control-Allow-Methods"] == "GET, POST"
    assert "*" not in "".join(good.headers.values())
    assert "Access-Control-Allow-Credentials" not in good.headers
    for origin in ("http://localhost:5173", "http://127.0.0.1:5174", "null", "*"):
        other = ask(origin)
        assert other.status_code == 400
        assert "Access-Control-Allow-Origin" not in other.headers
    assert ask(ORIGIN, method="DELETE").status_code == 400
    assert ask(ORIGIN, headers="x-other").status_code == 400


def test_unknown_origin_gets_no_permission_but_the_same_answer(client: TestClient) -> None:
    reply = call(client, "GET", "/portfolio", None, headers={"Origin": "http://evil.example"})
    assert reply.status_code == 401
    assert "Access-Control-Allow-Origin" not in reply.headers


async def nothing() -> None: ...


def waits_in_a_thread() -> None: ...


class AsyncByInstance:
    async def __call__(self) -> None: ...


def test_a_handler_the_deadline_cannot_stop_cannot_be_mounted() -> None:
    @wraps(nothing)
    async def decorated() -> None:
        await nothing()

    @wraps(nothing)
    def plainly_decorated() -> Any:
        return nothing()

    for good in (nothing, partial(nothing), partial(partial(nothing)), decorated):
        contract_router().add_api_route("/portfolio", good)
    for bad in (
        waits_in_a_thread,
        partial(waits_in_a_thread),
        plainly_decorated,
        lambda: None,
        AsyncByInstance(),
    ):
        with pytest.raises(RuntimeError, match="handler is not async: GET /api/v1/portfolio"):
            contract_router().add_api_route("/portfolio", bad)


async def waits_with_yield() -> AsyncIterator[None]:
    yield


def yields_in_a_thread() -> Iterator[None]:
    yield


async def needs_a_thread(value: Annotated[None, Depends(waits_in_a_thread)]) -> None: ...


async def needs_it_deeper(value: Annotated[None, Depends(needs_a_thread)]) -> None: ...


async def needs_the_account(account: CurrentAccount) -> None: ...


class Made:
    """FastAPI builds it in a thread."""


@pytest.mark.parametrize(
    "good",
    [nothing, partial(nothing), waits_with_yield, partial(waits_with_yield), needs_the_account],
)
def test_an_async_dependency_can_be_mounted(good: Any) -> None:
    contract_router().add_api_route("/portfolio", nothing, dependencies=[Depends(good)])


@pytest.mark.parametrize(
    ("bad", "named"),
    [
        (waits_in_a_thread, "waits_in_a_thread"),
        (partial(waits_in_a_thread), "partial"),
        (yields_in_a_thread, "yields_in_a_thread"),
        (needs_a_thread, "waits_in_a_thread"),
        (needs_it_deeper, "waits_in_a_thread"),
        (Made, "Made"),
        (AsyncByInstance(), "AsyncByInstance"),
    ],
)
def test_a_dependency_the_deadline_cannot_stop_cannot_be_mounted(bad: Any, named: str) -> None:
    async def by_parameter(value: Annotated[None, Depends(bad)]) -> None: ...

    of_the_router = contract_router()
    of_the_router.dependencies.append(Depends(bad))
    good = contract_router()
    good.add_api_route("/portfolio", nothing)
    message = f"^dependency is not async: {named} in GET /api/v1/portfolio$"
    with pytest.raises(RuntimeError, match=message):
        contract_router().add_api_route("/portfolio", by_parameter)
    with pytest.raises(RuntimeError, match=message):
        contract_router().add_api_route("/portfolio", nothing, dependencies=[Depends(bad)])
    with pytest.raises(RuntimeError, match=message):
        of_the_router.add_api_route("/portfolio", nothing)
    # Included routes are resolved later, so build_app refuses them whatever they need.
    outer = contract_router()
    outer.include_router(good, dependencies=[Depends(bad)])
    with pytest.raises(RuntimeError, match="route without contract access"):
        build_app(ORIGIN, [outer])


def test_a_route_without_declared_access_cannot_be_mounted() -> None:
    with pytest.raises(RuntimeError, match="not a contract operation"):
        contract_router().add_api_route("/portfolio/export", nothing)
    with pytest.raises(RuntimeError, match="not a contract operation"):
        contract_router().add_api_route("/portfolio", nothing, methods=["POST"])

    plain = APIRouter()
    plain.add_api_route(f"{PREFIX}/portfolio", nothing)
    nested = contract_router()
    nested.include_router(plain)
    subapp = contract_router()
    subapp.mount("/files", FastAPI())
    for router in (plain, nested, subapp):
        with pytest.raises(RuntimeError, match="route without contract access"):
            build_app(ORIGIN, [router])

    twice = contract_router()
    twice.add_api_route("/portfolio", nothing)
    twice.add_api_route("/portfolio", nothing)
    with pytest.raises(RuntimeError, match="mounted twice"):
        build_app(ORIGIN, [twice])


def test_no_schema_or_documentation_routes() -> None:
    app: ASGIApp = build_app(ORIGIN, [])
    with TestClient(app) as client:
        for path in ("/docs", "/redoc", "/openapi.json", f"{PREFIX}/openapi.json"):
            assert client.get(path).status_code == 404
