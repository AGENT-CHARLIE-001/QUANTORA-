"""Read-only MCP capability probe against an in-process server."""

import asyncio
import hashlib
import json
import logging
import threading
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
    handshake: str
    remote: str
    read_only: bool
    arguments: type[Wire]
    fingerprint: str


# Maintained by hand and the only source of permission. A server cannot add to it, and its hints
# and descriptions grant nothing. The identity, remote name and pin are synthetic.
APPROVED = {
    "read_bars": Approved(
        ("synthetic-history", "1"),
        "15bd21023aa9606573bdaa921d5d43cfc23b88b1e1a302692205226d3c29fcb7",
        "synthetic_history",
        True,
        ReadBars,
        "f6d65a28331a43851ca773380a2ddab4e2400bdd47364fa480fd6eb0ce389b12",
    )
}


def fingerprint(item: Tool | InitializeResult) -> str:
    """Hash everything the SDK keeps, unknown fields included, so any change needs a review."""
    # Not mode="json", which turns NaN and Infinity into null.
    definition = json.dumps(item.model_dump(by_alias=True), sort_keys=True)
    return hashlib.sha256(definition.encode()).hexdigest()


# One MCP probe at a time in the whole process, across tasks, event loops and threads.
_slot = threading.Lock()
_probing: ContextVar[bool] = ContextVar("probing", default=False)


@contextmanager
def _quiet() -> Iterator[None]:
    """Keep server text out of SDK logs, warnings and thread tracebacks while the slot is held.

    The SDK logs server messages verbatim, on the root logger and its own. Those records are
    dropped only from tasks that carry this probe's context.

    A thread carries no context, so one that started during the probe is taken to be the
    server's. Its warnings are dropped, and if it crashes only the fact is reported.

    The SDK server wraps every message in catch_warnings. Two messages handled at once swap the
    output back in the wrong order, even in one session. They never touch _showwarnmsg, the one
    function that every warning passes through, so the check sits there. The outer
    catch_warnings puts back what they leave behind.

    See the package docstring for what this cannot contain.
    """
    hooks = vars(warnings)
    show, crash = hooks["_showwarnmsg"], threading.excepthook
    before = set(threading.enumerate())

    def from_server() -> bool:
        return _probing.get() or threading.current_thread() not in before

    def on_warning(message: warnings.WarningMessage) -> None:
        if not from_server():
            show(message)

    def on_crash(args: threading.ExceptHookArgs) -> None:
        if from_server():
            if args.exc_type is SystemExit:
                return  # Not a crash. The default hook ignores it too.
            withheld = RuntimeError("detail withheld during an MCP probe")
            args = threading.ExceptHookArgs((RuntimeError, withheld, None, None))
        crash(args)

    def outside(_: logging.LogRecord) -> bool:
        return not _probing.get()

    # A logger's filters do not see records from its children, so each one is listed.
    loggers = [logging.root] + [
        logger
        for name, logger in list(logging.root.manager.loggerDict.items())
        if isinstance(logger, logging.Logger) and name.split(".")[0] in ("mcp", "client")
    ]
    with warnings.catch_warnings():
        hooks["_showwarnmsg"], threading.excepthook = on_warning, on_crash
        for logger in loggers:
            logger.addFilter(outside)
        token = _probing.set(True)
        try:
            yield
        finally:
            for logger in loggers:
                logger.removeFilter(outside)
            hooks["_showwarnmsg"], threading.excepthook = show, crash
            _probing.reset(token)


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


def _too_large(result: InitializeResult | ListToolsResult | CallToolResult) -> bool:
    """Bytes as the SDK encodes them. In process, the objects already exist by this point."""
    return len(result.model_dump_json(by_alias=True, exclude_none=True).encode()) > MAX_BYTES


async def _discover(session: ClientSession, approved: Approved, facts: dict[str, int]) -> Outcome:
    seen: list[str] = []
    extra = 0
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
        extra += sum(tool.name != approved.remote for tool in page.tools)
        facts["unapproved_tools"] = max(extra, facts.get("unapproved_tools", 0))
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
    facts: dict[str, int],
) -> Outcome | CallToolResult:
    found = await _discover(session, approved, facts)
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

    # Kept outside the attempts, so a timeout or a retry cannot lose them. No server text.
    facts: dict[str, int] = {}

    async def attempt() -> Outcome:
        changes: list[object] = []

        async def on_message(message: object) -> None:
            if isinstance(message, ServerNotification) and isinstance(
                message.root, ToolListChangedNotification
            ):
                changes.append(message)

        async with _connect(server, on_message) as (session, hello):
            # Instructions, website and the rest grant nothing, so a change is recorded only.
            facts["handshake_changed"] = fingerprint(hello) != approved.handshake
            if _too_large(hello):
                return Outcome("RESPONSE_TOO_LARGE")
            if (hello.serverInfo.name, hello.serverInfo.version) != approved.server:
                return Outcome("IDENTITY_MISMATCH")
            result = await _read(session, approved, checked, changes, facts)
        if isinstance(result, Outcome):
            return result
        code = _check(result, as_of)
        return Outcome(code, fingerprint=approved.fingerprint)

    # Refused rather than queued, so nobody waits, and a probe inside a probe cannot deadlock.
    if not _slot.acquire(blocking=False):
        return Diagnostic(provider="nse_mcp", code="PROBE_BUSY")
    try:
        with _quiet():
            result = await run("nse_mcp", DATA_SECONDS, attempt, jitter)
    finally:
        _slot.release()
    return Diagnostic.model_validate(result.model_dump() | facts)
