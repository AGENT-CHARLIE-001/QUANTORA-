"""One bounded logical read. Failures become codes here, so no exception text escapes."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import NamedTuple

import httpx

from .gate import Code, Diagnostic, Provider
from .shapes import Stale

DATA_SECONDS = 5.0
MODEL_SECONDS = 25.0
DEADLINE_SECONDS = 60.0
ATTEMPTS = 3
MAX_BYTES = 256 * 1024
_TRANSIENT: frozenset[Code] = frozenset({"TIMEOUT", "RATE_LIMITED", "SOURCE_UNAVAILABLE"})


class Outcome(NamedTuple):
    code: Code
    retry_after: float = 0.0
    fingerprint: str | None = None


def default_jitter() -> float:
    return random.uniform(0, 0.25)


async def _once(attempt: Callable[[], Awaitable[Outcome]], seconds: float) -> Outcome:
    try:
        async with asyncio.timeout(seconds):
            return await attempt()
    except (TimeoutError, httpx.TimeoutException):
        return Outcome("TIMEOUT")
    except httpx.NetworkError:
        return Outcome("SOURCE_UNAVAILABLE")
    except Stale:
        return Outcome("STALE_DATA")
    except (ValueError, ArithmeticError, RecursionError):
        # Pydantic, JSON, Unicode and Decimal failures from untrusted content.
        return Outcome("INVALID_OUTPUT")
    except Exception:
        return Outcome("PROVIDER_ERROR")


async def run(
    provider: Provider,
    seconds: float,
    attempt: Callable[[], Awaitable[Outcome]],
    jitter: Callable[[], float] = default_jitter,
) -> Diagnostic:
    """Clock and sleep are the running loop's, so a test loop with virtual time never waits."""
    clock = asyncio.get_running_loop().time
    start = clock()
    deadline = start + DEADLINE_SECONDS
    number = 0
    while True:
        number += 1
        outcome = await _once(attempt, min(seconds, deadline - clock()))
        if outcome.code not in _TRANSIENT or number == ATTEMPTS:
            break
        delay = max(outcome.retry_after, 0.5 * number) + jitter()
        if clock() + delay >= deadline:
            break
        await asyncio.sleep(delay)
    return Diagnostic(
        provider=provider,
        code=outcome.code,
        attempts=number,
        elapsed_ms=round((clock() - start) * 1000),
        schema_fingerprint=outcome.fingerprint,
    )
