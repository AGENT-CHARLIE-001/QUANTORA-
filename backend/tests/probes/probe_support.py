"""Virtual time, activation settings and synthetic payloads shared by the probe tests."""

import asyncio
import copy
import json
import selectors
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

import httpx

from scripts.probes.gate import Diagnostic, Provider

AS_OF = datetime(2026, 1, 7, 12, tzinfo=UTC)
SECRET = "CANARY-credential-7f3a"
ACCESS: dict[Provider, tuple[str, str]] = {
    "nvidia": ("QUANTORA_PROBE_NVIDIA_PERMITTED", "NVIDIA_API_KEY"),
    "upstox": ("QUANTORA_PROBE_UPSTOX_PERMITTED", "UPSTOX_ACCESS_TOKEN"),
    "nse_mcp": ("QUANTORA_PROBE_NSE_MCP_PERMITTED", "NSE_MCP_TOKEN"),
}


def connected(provider: Provider) -> dict[str, str]:
    permission, credential = ACCESS[provider]
    return {"QUANTORA_MODE": "connected_evaluation", permission: "true", credential: SECRET}


class _Selector(selectors.SelectSelector):
    """Waiting advances the clock instead of the wall."""

    now = 0.0

    def select(self, timeout: float | None = None) -> Any:
        ready = super().select(0)
        if not ready:
            assert timeout is not None, "deadlock"
            self.now += timeout
            assert self.now < 1_000, "unbounded wait"
        return ready


class VirtualLoop(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self._virtual = _Selector()
        super().__init__(self._virtual)

    def time(self) -> float:
        return self._virtual.now


def run[T](work: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(work, loop_factory=VirtualLoop)


def no_jitter() -> float:
    return 0.0


class Script:
    """Replay one step per request. The last step repeats."""

    def __init__(self, *steps: httpx.Response | Exception | Callable[[], Any]) -> None:
        self.steps = steps
        self.requests: list[httpx.Request] = []
        self.times: list[float] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        step = self.steps[min(len(self.requests), len(self.steps) - 1)]
        self.requests.append(request)
        self.times.append(asyncio.get_running_loop().time())
        if isinstance(step, Exception):
            raise step
        if isinstance(step, httpx.Response):
            return step
        return await step()  # type: ignore[no-any-return]


async def hang() -> httpx.Response:
    await asyncio.sleep(10_000)
    raise AssertionError("the attempt was not bounded")


_BARS = [
    ("2026-01-05T10:00:00+00:00", "2026-01-05T10:01:00+00:00"),
    ("2026-01-06T10:00:00+00:00", "2026-01-06T10:01:00+00:00"),
]
_SERIES: dict[str, Any] = {
    "instrument_id": "I1",
    "symbol": "SYNTH",
    "exchange": "NSE",
    "interval": "1d",
    "currency": "INR",
    "adjustment_basis": "unadjusted",
    "bars": [
        {
            "observed_at": observed,
            "available_at": available,
            "open": "1500.10",
            "high": "1510",
            "low": "1490.05",
            "close": "1505.5",
            "volume": 100,
        }
        for observed, available in _BARS
    ],
}


def series() -> dict[str, Any]:
    return copy.deepcopy(_SERIES)


def selection(tool: str = "read_bars", **extra: object) -> dict[str, Any]:
    arguments = {
        "instrument_ref": "I1",
        "interval_code": "1d",
        "window_ref": "W1",
        "basis": "unadjusted",
    }
    return {"tool": tool, "arguments": arguments | extra}


def completion(content: object, finish_reason: str = "stop") -> dict[str, Any]:
    text = content if isinstance(content, str) else json.dumps(content)
    message = {"role": "assistant", "content": text}
    return {
        "model": "synthetic-model",
        "choices": [{"finish_reason": finish_reason, "message": message}],
    }


def summary(result: Diagnostic) -> tuple[str, int]:
    return result.code, result.attempts
