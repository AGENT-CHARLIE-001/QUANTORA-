"""Read-only MCP capability probe against an in-process server."""

import asyncio
import hashlib
import json
import logging
import warnings
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any, NamedTuple

from mcp import ClientSession
from mcp.client.session import MessageHandlerFnT
from mcp.server import Server
from mcp.shared.memory import create_client_server_memory_streams
from mcp.types import (
    CallToolResult,
    InitializeResult,
    ListToolsResult,
    PaginatedRequestParams,
    ServerNotification,
    Tool,
    ToolListChangedNotification,
)
from pydantic import SecretStr, ValidationError

from app.contracts.common import Wire

from .call import DATA_SECONDS, MAX_BYTES, Outcome, default_jitter, run
from .gate import Code, Diagnostic, gate
from .shapes import ReadBars, Stale, parse_series

MAX_PAGES = 5


class Approved(NamedTuple):
    server: tuple[str, str]
    remote: str
    read_only: bool
    arguments: type[Wire]
    fingerprint: str


# Maintained by hand and the only source of permission. A server cannot add to it, and its hints
# and descriptions grant nothing. The identity, remote name and pin are synthetic.
APPROVED = {
    "read_bars": Approved(
        ("synthetic-history", "1"),
        "synthetic_history",
        True,
        ReadBars,
        "f6d65a28331a43851ca773380a2ddab4e2400bdd47364fa480fd6eb0ce389b12",
    )
}


def fingerprint(tool: Tool) -> str:
    """Hash everything the SDK keeps, unknown fields included, so any change needs a review."""
    definition = json.dumps(tool.model_dump(mode="json", by_alias=True), sort_keys=True)
    return hashlib.sha256(definition.encode()).hexdigest()


_probing: ContextVar[bool] = ContextVar("probing", default=False)
_open = 0
_warning_state: Any = None


@contextmanager
def _quiet() -> Iterator[None]:
    """Drop SDK records from this probe only. The SDK logs server messages verbatim.

    The SDK uses the root logger and its own. Tasks it starts inherit this context, other tasks
    do not. Each probe adds and removes its own filter, so overlap in any order is safe.

    The SDK server also wraps each message in catch_warnings, which does not survive overlap and
    can leave warnings captured for good. The last probe to finish restores what the first found.
    """
    global _open, _warning_state

    def outside(_: logging.LogRecord) -> bool:
        return not _probing.get()

    # A logger's filters do not see records from its children, so each one is listed.
    loggers = [logging.root] + [
        logger
        for name, logger in list(logging.root.manager.loggerDict.items())
        if isinstance(logger, logging.Logger) and name.split(".")[0] in ("mcp", "client")
    ]
    if not _open:
        _warning_state = warnings.catch_warnings()
        _warning_state.__enter__()
    _open += 1
    for logger in loggers:
        logger.addFilter(outside)
    token = _probing.set(True)
    try:
        yield
    finally:
        _probing.reset(token)
        for logger in loggers:
            logger.removeFilter(outside)
        _open -= 1
        if not _open:
            _warning_state.__exit__(None, None, None)


@asynccontextmanager
async def _connect(
    server: Server[Any, Any], on_message: MessageHandlerFnT
) -> AsyncIterator[tuple[ClientSession, InitializeResult]]:
    """The SDK's in-memory helper, keeping the initialize result that it discards."""
    async with create_client_server_memory_streams() as (local, remote), asyncio.TaskGroup() as tg:
        running = tg.create_task(server.run(*remote, server.create_initialization_options()))
        try:
            async with ClientSession(*local, message_handler=on_message) as session:
                yield session, await session.initialize()
        finally:
            running.cancel()


def _too_large(result: ListToolsResult | CallToolResult) -> bool:
    """Bytes as the SDK encodes them. In process, the objects already exist by this point."""
    return len(result.model_dump_json(by_alias=True, exclude_none=True).encode()) > MAX_BYTES


async def _discover(session: ClientSession, approved: Approved) -> Outcome:
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
        if _too_large(page):
            return Outcome("RESPONSE_TOO_LARGE")
        seen += [fingerprint(tool) for tool in page.tools if tool.name == approved.remote]
        cursor = page.nextCursor
        if cursor is None:
            break
    else:
        return Outcome("RESPONSE_TOO_LARGE")
    if not seen:
        return Outcome("CAPABILITY_MISSING")
    if seen != [approved.fingerprint]:
        return Outcome("SCHEMA_DRIFT", fingerprint=seen[-1])
    return Outcome("SYNTHETIC_OK", fingerprint=approved.fingerprint)


async def _read(
    session: ClientSession,
    approved: Approved,
    arguments: dict[str, object],
    changes: list[object],
) -> Outcome | CallToolResult:
    found = await _discover(session, approved)
    if found.code != "SYNTHETIC_OK":
        return found
    if changes:
        return Outcome("SCHEMA_DRIFT")
    try:
        result = await session.call_tool(approved.remote, arguments)
    except (RuntimeError, ValueError):
        return Outcome("INVALID_OUTPUT", fingerprint=approved.fingerprint)
    return Outcome("SCHEMA_DRIFT") if changes else result


def _check(result: CallToolResult, as_of: datetime) -> Code:
    if result.isError:
        return "PROVIDER_ERROR"
    if _too_large(result):
        return "RESPONSE_TOO_LARGE"
    try:
        parse_series(result.structuredContent, as_of)
    except Stale:
        return "STALE_DATA"
    except ValueError:
        return "INVALID_OUTPUT"
    return "SYNTHETIC_OK"


async def probe_mcp(
    env: Mapping[str, str],
    server: object,
    alias: str,
    arguments: Mapping[str, object],
    *,
    as_of: datetime,
    jitter: Callable[[], float] = default_jitter,
) -> Diagnostic:
    grant = gate("nse_mcp", env)
    if not isinstance(grant, SecretStr):
        return Diagnostic(provider="nse_mcp", code=grant)
    if not isinstance(server, Server):
        return Diagnostic(provider="nse_mcp", code="LIVE_TRANSPORT_DENIED")
    approved = APPROVED.get(alias)
    if approved is None or not approved.read_only:
        return Diagnostic(provider="nse_mcp", code="TOOL_DENIED")
    try:
        checked = approved.arguments.model_validate(dict(arguments)).model_dump()
    except ValidationError:
        return Diagnostic(provider="nse_mcp", code="INVALID_ARGUMENT")

    async def attempt() -> Outcome:
        changes: list[object] = []

        async def on_message(message: object) -> None:
            if isinstance(message, ServerNotification) and isinstance(
                message.root, ToolListChangedNotification
            ):
                changes.append(message)

        async with _connect(server, on_message) as (session, hello):
            if (hello.serverInfo.name, hello.serverInfo.version) != approved.server:
                return Outcome("IDENTITY_MISMATCH")
            result = await _read(session, approved, checked, changes)
        if isinstance(result, Outcome):
            return result
        code = _check(result, as_of)
        return Outcome(code, fingerprint=approved.fingerprint)

    with _quiet():
        return await run("nse_mcp", DATA_SECONDS, attempt, jitter)
