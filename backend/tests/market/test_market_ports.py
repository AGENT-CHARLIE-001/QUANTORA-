"""External sources stay shut, and the guard would notice if one opened a connection."""

import ast
import inspect
import socket
from datetime import date, datetime

import pytest

from app.contracts.market import Interval
from app.integrations.market import ports
from tests.market.test_market_freshness import CALENDAR, at

MODES = ["offline_replay", "connected_evaluation", "personal_live", "live", ""]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("port", ports.PORTS, ids=lambda port: port.name)
async def test_every_port_refuses_in_every_mode(port: ports.InactivePort, mode: str) -> None:
    day = date(2026, 12, 14)
    with pytest.raises(ports.SourceRefused) as history:
        await port.bars(mode=mode, instrument_id="sim_abc", interval="1d", first=day, last=day)
    with pytest.raises(ports.SourceRefused) as quote:
        await port.quote(mode=mode, instrument_id="sim_abc")
    assert history.value.code == quote.value.code == "SOURCE_UNAVAILABLE"


def test_credentials_and_flags_do_not_open_a_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPSTOX_ENABLED", "true")
    monkeypatch.setenv("UPSTOX_ANALYTICS_TOKEN", "synthetic")
    coroutine = ports.UPSTOX_REST.quote(mode="personal_live", instrument_id="sim_abc")
    with pytest.raises(ports.SourceRefused) as refused:
        coroutine.send(None)
    assert "synthetic" not in str(refused.value)


def test_ports_import_nothing_that_can_connect() -> None:
    tree = ast.parse(inspect.getsource(ports))
    found = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import)]
    assert found == {
        "datetime",
        "typing",
        "app.contracts.common",
        "app.contracts.market",
        "app.modules.market.freshness",
    }


@pytest.mark.asyncio
async def test_the_guard_records_a_port_that_connects(egress: list[str]) -> None:
    class Leaking(ports.InactivePort):
        def _refuse(self) -> None:  # type: ignore[override]
            socket.create_connection(("192.0.2.1", 443), timeout=1)

    with pytest.raises(OSError, match="network blocked"):
        await Leaking("leak").quote(mode="offline_replay", instrument_id="sim_abc")
    assert egress
    egress.clear()  # Only here, because this attempt is the point of the test.


@pytest.mark.parametrize(
    ("start", "interval", "close"),
    [
        (at("11:00:00"), "1m", at("11:01:00")),  # FR-110
        (at("00:00:00"), "1d", at("15:30:00")),  # FR-111
        (at("00:00:00", "2026-12-12"), "1d", None),  # FR-112, no session that day
        (at("00:00:00", "2026-12-21"), "1d", None),
    ],
)
def test_upstox_start_becomes_our_close(
    start: datetime, interval: Interval, close: datetime | None
) -> None:
    assert ports.upstox_close(start, interval, CALENDAR) == close


@pytest.mark.parametrize("interval", ["1m", "1d"])
def test_a_candle_start_without_a_zone_is_refused(interval: Interval) -> None:
    with pytest.raises(ValueError, match="time zone"):
        ports.upstox_close(datetime(2026, 12, 15), interval, CALENDAR)
