"""Market and model probes over a mock transport."""

from collections.abc import Callable, Mapping
from contextlib import aclosing
from datetime import datetime
from typing import Annotated, Literal

import httpx
from pydantic import Field, SecretStr, ValidationError

from app.contracts.common import Array, Wire

from .call import DATA_SECONDS, MAX_BYTES, MODEL_SECONDS, Outcome, default_jitter, run
from .gate import Code, Diagnostic, Provider, gate
from .shapes import ReadActions, ReadBars, loads, parse_series

MARKET_URL = "https://market.invalid/bars?instrument=I1&interval=1d&window=W1"
MODEL_URL = "https://model.invalid/chat/completions"
MODEL = "synthetic-model"
PROMPT = "Synthetic check. Reply with JSON choosing one tool to read bars for I1 over W1."
TOOLS: dict[str, type[Wire]] = {"read_bars": ReadBars, "read_actions": ReadActions}

_STATUS: dict[int, Code] = {
    401: "CREDENTIAL_REJECTED",
    403: "CREDENTIAL_REJECTED",
    429: "RATE_LIMITED",
    500: "SOURCE_UNAVAILABLE",
    502: "SOURCE_UNAVAILABLE",
    503: "SOURCE_UNAVAILABLE",
    504: "SOURCE_UNAVAILABLE",
}


class Message(Wire):
    role: Literal["assistant"]
    content: str


class Choice(Wire):
    finish_reason: Literal["stop", "length"]
    message: Message


class Completion(Wire):
    model: Literal["synthetic-model"]
    choices: Annotated[Array[Choice], Field(min_length=1, max_length=1)]


class Selection(Wire):
    tool: str
    arguments: dict[str, object]


def _retry_after(headers: httpx.Headers) -> float:
    value = headers.get("Retry-After")
    if value is None:
        return 0.0
    # ponytail: HTTP-date and malformed values stop retrying. Parse dates if a provider sends them.
    if len(value) > 9 or not (value.isascii() and value.isdigit()):
        return float("inf")
    return float(value)


async def _exchange(
    transport: httpx.AsyncBaseTransport, request: httpx.Request, check: Callable[[bytes], Code]
) -> Outcome:
    if request.url.scheme != "https":
        return Outcome("REQUEST_REJECTED")
    # Calling the transport directly means no redirects, proxies, cookies, decompression or
    # httpx request logging.
    response = await transport.handle_async_request(request)
    async with aclosing(response):
        if response.status_code != 200:
            code = _STATUS.get(response.status_code, "REQUEST_REJECTED")
            return Outcome(code, _retry_after(response.headers))
        if not isinstance(response.stream, httpx.AsyncByteStream):
            return Outcome("PROVIDER_ERROR")
        body = bytearray()
        async for chunk in response.stream:
            body += chunk
            if len(body) > MAX_BYTES:
                return Outcome("RESPONSE_TOO_LARGE")
    return Outcome(check(bytes(body)))


async def _probe(
    provider: Provider,
    env: Mapping[str, str],
    transport: httpx.AsyncBaseTransport,
    seconds: float,
    build: Callable[[dict[str, str]], httpx.Request],
    check: Callable[[bytes], Code],
    jitter: Callable[[], float],
) -> Diagnostic:
    grant = gate(provider, env)
    if not isinstance(grant, SecretStr):
        return Diagnostic(provider=provider, code=grant)
    if not isinstance(transport, httpx.MockTransport):
        return Diagnostic(provider=provider, code="LIVE_TRANSPORT_DENIED")
    headers = {
        "Authorization": f"Bearer {grant.get_secret_value()}",
        "Accept-Encoding": "identity",
    }
    return await run(provider, seconds, lambda: _exchange(transport, build(headers), check), jitter)


async def probe_market(
    env: Mapping[str, str],
    transport: httpx.AsyncBaseTransport,
    *,
    as_of: datetime,
    jitter: Callable[[], float] = default_jitter,
) -> Diagnostic:
    def check(body: bytes) -> Code:
        parse_series(loads(body), as_of)
        return "SYNTHETIC_OK"

    def build(headers: dict[str, str]) -> httpx.Request:
        return httpx.Request("GET", MARKET_URL, headers=headers)

    return await _probe("upstox", env, transport, DATA_SECONDS, build, check, jitter)


def check_model(body: bytes) -> Code:
    choice = Completion.model_validate(loads(body)).choices[0]
    if choice.finish_reason == "length":
        return "OUTPUT_TRUNCATED"
    selection = Selection.model_validate(loads(choice.message.content))
    if selection.tool not in TOOLS:
        return "TOOL_DENIED"
    try:
        TOOLS[selection.tool].model_validate(selection.arguments)
    except ValidationError:
        return "INVALID_ARGUMENT"
    return "SYNTHETIC_OK"


async def probe_model(
    env: Mapping[str, str],
    transport: httpx.AsyncBaseTransport,
    *,
    jitter: Callable[[], float] = default_jitter,
) -> Diagnostic:
    body = {"model": MODEL, "messages": [{"role": "user", "content": PROMPT}], "temperature": 0}

    def build(headers: dict[str, str]) -> httpx.Request:
        return httpx.Request("POST", MODEL_URL, headers=headers, json=body)

    return await _probe("nvidia", env, transport, MODEL_SECONDS, build, check_model, jitter)
