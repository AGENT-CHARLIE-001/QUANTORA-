"""The request boundary: request IDs, safe errors, access before the body, and CORS.

A route takes its scope, body, query and success status from the contract inventory, so it cannot be
mounted without declared access. build_app refuses anything else.
"""

import asyncio
import inspect
import secrets
import time
from collections import Counter
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Protocol

import structlog
from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ValidationError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.contracts.common import MAX_JSON_BYTES, StreamHeaders, WriteHeaders
from app.contracts.routes import PREFIX, ROUTES
from app.core import logs
from app.core.errors import (
    ApiError,
    Forbidden,
    Invalid,
    NotFound,
    TooLarge,
    Unauthenticated,
    describe,
    envelope,
    issues,
    safe,
)

# Seconds for one request, apart from a stream's body. Above one 10 s database statement with its
# 1 s answer margin, and below the 15 s after which the client gives up and never sees the answer.
DEADLINE = 13
CONTRACT = {(route.method, PREFIX + route.path): route for route in ROUTES}

log = structlog.get_logger("quantora.http")


@dataclass(frozen=True, slots=True)
class Caller:
    """The verified principal. Take the account from here and never from the request."""

    principal_id: str
    role: str
    scopes: frozenset[str]
    account_id: str | None = None
    dataset_id: str | None = None
    replay_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Account:
    """The caller's own account. replay_at is the clock of this request."""

    principal_id: str
    scopes: frozenset[str]
    account_id: str
    dataset_id: str
    replay_at: datetime


class Authenticator(Protocol):
    async def authenticate(self, bearer: str | None, api_key: str | None) -> Caller: ...


def _one(request: Request, name: str) -> str | None:
    values = request.headers.getlist(name)
    if len(values) > 1:
        raise Unauthenticated(reason="repeated_header")
    return values[0] if values else None


async def _authorise(request: Request, scope: str) -> Account:
    bearer, key = _one(request, "Authorization"), _one(request, "X-API-Key")
    if (bearer is None) == (key is None):
        raise Unauthenticated(reason="no_credential" if key is None else "two_credentials")
    caller = await request.app.state.authenticator.authenticate(bearer, key)
    if scope not in caller.scopes:
        raise Forbidden(reason="scope")
    if caller.account_id is None or caller.dataset_id is None or caller.replay_at is None:
        raise Forbidden(reason="no_account")
    return Account(
        principal_id=caller.principal_id,
        scopes=caller.scopes,
        account_id=caller.account_id,
        dataset_id=caller.dataset_id,
        replay_at=caller.replay_at,
    )


async def _limited_body(request: Request) -> bytes:
    declared = request.headers.get("Content-Length", "")
    if declared.isascii() and declared.isdecimal() and len(declared) > 9:
        raise TooLarge
    if declared.isascii() and declared.isdecimal() and int(declared) > MAX_JSON_BYTES:
        raise TooLarge
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_JSON_BYTES:
            raise TooLarge
    return bytes(body)


def _check_query(request: Request, model: type[BaseModel]) -> None:
    """The contract model decides, whatever types the handler declares (D-8)."""
    names = set(model.model_fields)
    sent = Counter(name for name, _ in request.query_params.multi_items())
    found = [(name, "duplicate") for name, count in sent.items() if name in names and count > 1]
    if any(name not in names for name in sent):
        found.append(("query", "unexpected_field"))
    if found:
        raise Invalid(fields=found)
    _validate(model, dict(request.query_params), "query")


def _validate(model: type[BaseModel], values: dict[str, str], place: str) -> None:
    try:
        model.model_validate(values)
    except ValidationError as error:
        found = error.errors(include_input=False, include_url=False)
        raise Invalid(
            fields=issues([{**item, "loc": (place, *item["loc"])} for item in found])
        ) from None


def _check_headers(request: Request, model: type[WriteHeaders] | type[StreamHeaders]) -> None:
    """Only the headers that the contract names reach the model (D-10)."""
    names = {
        field.alias
        for field in model.model_fields.values()
        if field.alias and field.alias not in ("Authorization", "X-API-Key")
    }
    sent = {name: request.headers.getlist(name) for name in names}
    if repeated := [(name, "duplicate") for name, values in sent.items() if len(values) > 1]:
        raise Invalid(fields=[(n, c) for n, c in repeated if n != "Accept"])
    # The credential was verified before. The model only needs one of the right form.
    values = {"X-API-Key": "verified"} | {name: v[0] for name, v in sent.items() if v}
    _validate(model, values, "header")


class ContractRoute(APIRoute):
    """Checks access, then size, query and headers, before FastAPI reads the body.

    The deadline can stop only async code. A plain def runs in a thread, where a write could still
    be stored after the caller got its 503. So a handler must be async, and so must every
    dependency, also one that another dependency needs. Only MEMORY_READERS may be plain.
    """

    def __init__(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        methods = sorted(options.get("methods") or ["GET"])
        if len(methods) != 1 or (methods[0], path) not in CONTRACT:
            raise RuntimeError(f"not a contract operation: {' '.join(methods)} {path}")
        # Sees through functools.partial. A decorator must itself be async.
        if not inspect.iscoroutinefunction(endpoint):
            raise RuntimeError(f"handler is not async: {methods[0]} {path}")
        self.contract = CONTRACT[methods[0], path]
        options["status_code"] = self.contract.status
        if self.contract.media_type == "application/json":
            options["response_model"] = self.contract.response
        super().__init__(path, endpoint, **options)
        # Includes those of the router. build_app refuses a router inside another one.
        if plain := _plain(self.dependant):
            raise RuntimeError(f"dependency is not async: {plain} in {methods[0]} {path}")

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()
        contract = self.contract

        async def guarded(request: Request) -> Response:
            async with asyncio.timeout(DEADLINE):
                if contract.scope is not None:
                    request.state.account = await _authorise(request, contract.scope)
                if contract.method == "POST":
                    body = await _limited_body(request)
                    if body and contract.body is None:
                        raise Invalid(fields=[("body", "unexpected_field")])
                    request = _replay(request, body)
                if contract.query is not None:
                    _check_query(request, contract.query)
                if contract.headers is not None and issubclass(
                    contract.headers, (WriteHeaders, StreamHeaders)
                ):
                    _check_headers(request, contract.headers)
                return await handle(request)

        return guarded


def _plain(dependant: Dependant) -> str | None:
    """The name of the first dependency that FastAPI would run in a thread."""
    for needed in dependant.dependencies:
        call = needed.call
        is_async = inspect.iscoroutinefunction(call) or inspect.isasyncgenfunction(call)
        if not is_async and call not in MEMORY_READERS:
            return getattr(call, "__qualname__", type(call).__qualname__)
        if found := _plain(needed):
            return found
    return None


def _replay(request: Request, body: bytes) -> Request:
    """The same request with its body already read."""
    unread = True

    async def receive() -> Message:
        nonlocal unread
        if unread:
            unread = False
            return {"type": "http.request", "body": body, "more_body": False}
        return await request.receive()

    return Request(request.scope, receive)


def contract_router() -> APIRouter:
    """Give each route its full contract path without the prefix, for example "/portfolio"."""
    return APIRouter(prefix=PREFIX, route_class=ContractRoute)


def _account(request: Request) -> Account:
    account = request.state.account
    assert isinstance(account, Account)
    return account


CurrentAccount = Annotated[Account, Depends(_account)]
# Plain dependencies that only read values already in memory. They neither wait nor write.
MEMORY_READERS: tuple[Callable[..., Any], ...] = (_account,)


class Boundary:
    """Outside FastAPI, so that every answer has a request ID and no exception reaches a server log."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        request_id = f"req_{secrets.token_hex(16)}"
        scope.setdefault("state", {})["request_id"] = request_id
        status = 0

        async def answer(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["Cache-Control"] = "no-store"
            await send(message)

        facts: dict[str, str] = {}
        try:
            await self.app(scope, receive, answer)
        except Exception as error:
            facts = describe(error)
            if not status:
                response = envelope(safe(error), request_id)
                if scope["method"] == "HEAD":
                    response.body = b""
                await response(scope, receive, answer)
        finally:
            route = scope.get("route")
            log.info(
                "request",
                request_id=request_id,
                method=scope["method"],
                # The template. A path or query can hold whatever the caller typed.
                route=getattr(route, "path", None),
                status=status,
                elapsed_ms=round((time.monotonic() - start) * 1000),
                reason=scope["state"].get("reason"),
                **facts,
            )


async def _on_error(request: Request, error: Exception) -> Response:
    known = safe(error)
    request.state.reason = known.reason
    response = envelope(known, request.state.request_id)
    if request.method == "HEAD":
        response.body = b""
    return response


async def _on_invalid(request: Request, error: Exception) -> Response:
    assert isinstance(error, RequestValidationError)
    found = error.errors()
    sent = [item for item in found if item["loc"][0] != "path"]
    # A malformed ID in the path is the generic 404, but only once the rest is valid.
    return await _on_error(request, Invalid(fields=issues(sent)) if sent else NotFound())


async def _on_http(request: Request, error: Exception) -> Response:
    """Unknown paths and methods. FastAPI's own message is not repeated."""
    assert isinstance(error, HTTPException)
    known: ApiError = NotFound()
    if error.status_code == 405:
        known = ApiError("This method is not supported here.", code="METHOD_NOT_ALLOWED")
        known.status = 405
    elif error.status_code == 400:  # Bytes that are not UTF-8, or nesting that is too deep.
        known = Invalid(fields=[("body", "invalid_format")])
    elif error.status_code != 404:
        known = ApiError(reason="unexpected")
    response = await _on_error(request, known)
    response.headers.update(error.headers or {})
    return response


Lifespan = Callable[[FastAPI], Any]


def build_app(
    allowed_origin: str, routers: list[APIRouter], lifespan: Lifespan | None = None
) -> ASGIApp:
    """The finished application. CORS is outermost, so a browser can read every error."""
    logs.configure()
    app = FastAPI(
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        redirect_slashes=False,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
        exception_handlers={
            RequestValidationError: _on_invalid,
            HTTPException: _on_http,
            ApiError: _on_error,
            Exception: _on_error,
        },
    )
    routes: list[ContractRoute] = []
    for route in [route for router in routers for route in router.routes]:
        if type(route) is not ContractRoute:
            raise RuntimeError(f"route without contract access: {getattr(route, 'path', route)}")
        routes.append(route)
    if repeated := [
        key for key, n in Counter((r.contract.method, r.path) for r in routes).items() if n > 1
    ]:
        raise RuntimeError(f"operation mounted twice: {repeated}")
    app.router.routes.extend(routes)
    return CORSMiddleware(
        Boundary(app),
        allow_origins=[allowed_origin],
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Authorization",
            "X-API-Key",
            "Content-Type",
            "Idempotency-Key",
            "Last-Event-ID",
        ],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
