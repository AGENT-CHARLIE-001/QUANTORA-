"""Read-only MCP capability probe against an in-process server."""

import hashlib
import json
import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from typing import NamedTuple

from mcp import ClientSession
from mcp.server import Server
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import CallToolResult, PaginatedRequestParams, Tool
from pydantic import SecretStr, ValidationError

from app.contracts.common import Wire

from .call import DATA_SECONDS, MAX_BYTES, Outcome, default_jitter, run
from .gate import Code, Diagnostic, gate
from .shapes import ReadBars, parse_series

MAX_PAGES = 5


class Approved(NamedTuple):
    remote: str
    arguments: type[Wire]
    fingerprint: str


# Maintained by hand. A server cannot add to this map. The remote name and pin are synthetic.
APPROVED = {
    "read_bars": Approved(
        "synthetic_history",
        ReadBars,
        "3b89757a3abd6afa23ba9c483c1a58f1d9ea2937b2a0a265dd8278826128fbf0",
    )
}


def fingerprint(tool: Tool) -> str:
    """Hash both schemas. The SDK validates results against the server's output schema."""
    schemas = json.dumps([tool.inputSchema, tool.outputSchema], sort_keys=True)
    return hashlib.sha256(schemas.encode()).hexdigest()


@contextmanager
def _quiet() -> Iterator[None]:
    """The SDK logs rejected server messages verbatim, partly on the root logger."""
    # ponytail: process-wide while a session is open. Use a filter if probes ever share a process.
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(previous)


async def _discover(session: ClientSession, approved: Approved) -> Outcome:
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
        if len(page.model_dump_json()) > MAX_BYTES:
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
    return Outcome("OK", fingerprint=approved.fingerprint)


async def _read(
    session: ClientSession, approved: Approved, arguments: dict[str, object]
) -> Outcome | CallToolResult:
    found = await _discover(session, approved)
    if found.code != "OK":
        return found
    try:
        return await session.call_tool(approved.remote, arguments)
    except (RuntimeError, ValueError):
        return Outcome("INVALID_OUTPUT", fingerprint=approved.fingerprint)


def _check(result: CallToolResult, as_of: datetime) -> Code:
    if result.isError:
        return "PROVIDER_ERROR"
    if len(result.model_dump_json()) > MAX_BYTES:
        return "RESPONSE_TOO_LARGE"
    try:
        parse_series(result.structuredContent, as_of)
    except ValueError:
        return "INVALID_OUTPUT"
    return "OK"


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
    if approved is None:
        return Diagnostic(provider="nse_mcp", code="TOOL_DENIED")
    try:
        checked = approved.arguments.model_validate(dict(arguments)).model_dump()
    except ValidationError:
        return Diagnostic(provider="nse_mcp", code="INVALID_ARGUMENT")

    async def attempt() -> Outcome:
        async with create_connected_server_and_client_session(server) as session:
            result = await _read(session, approved, checked)
        if isinstance(result, Outcome):
            return result
        code = _check(result, as_of)
        return Outcome(code, fingerprint=approved.fingerprint)

    with _quiet():
        return await run("nse_mcp", DATA_SECONDS, attempt, jitter)
