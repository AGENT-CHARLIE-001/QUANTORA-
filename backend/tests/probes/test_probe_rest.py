import asyncio
import json
import logging
import traceback
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest

from scripts.probes import rest
from scripts.probes.gate import Diagnostic
from scripts.probes.rest import probe_market, probe_model
from scripts.probes.shapes import loads, parse_series
from tests.probes.probe_support import (
    AS_OF,
    BAD_WINDOWS,
    SECRET,
    WINDOW_AS_OF,
    Script,
    completion,
    connected,
    hang,
    no_jitter,
    run,
    selection,
    series,
    summary,
)


def market(
    script: Script, jitter: Callable[[], float] = no_jitter, as_of: datetime = AS_OF
) -> Diagnostic:
    transport = httpx.MockTransport(script)
    return run(probe_market(connected("upstox"), transport, as_of=as_of, jitter=jitter))


def model(script: Script) -> Diagnostic:
    transport = httpx.MockTransport(script)
    return run(probe_model(connected("nvidia"), transport, jitter=no_jitter))


def ok() -> httpx.Response:
    return httpx.Response(200, json=series())


def status(code: int, **headers: str) -> httpx.Response:
    return httpx.Response(code, headers={k.replace("_", "-"): v for k, v in headers.items()})


# Transport


def test_requests_use_the_fixed_target_and_credential() -> None:
    script = Script(ok())
    assert summary(market(script)) == ("SYNTHETIC_OK", 1)
    request = script.requests[0]
    # Literal values, so changing the constant in the code fails here.
    assert request.method == "GET"
    assert str(request.url) == "https://market.invalid/bars?instrument=I1&interval=1d&window=W1"
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert request.headers["Accept-Encoding"] == "identity"

    script = Script(httpx.Response(200, json=completion(selection())))
    assert summary(model(script)) == ("SYNTHETIC_OK", 1)
    request = script.requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://model.invalid/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert request.headers["Accept-Encoding"] == "identity"
    assert SECRET not in request.content.decode()


def test_a_downgraded_target_is_never_contacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rest, "MARKET_URL", "http://market.invalid/bars")
    monkeypatch.setattr(rest, "MODEL_URL", "http://model.invalid/chat/completions")
    for probe in (market, model):
        script = Script(ok())
        assert summary(probe(script)) == ("REQUEST_REJECTED", 1)
        assert script.requests == []


def test_attempts_are_capped_at_five_seconds_for_data() -> None:
    script = Script(hang)
    result = market(script)
    assert summary(result) == ("TIMEOUT", 3)
    # 5 s, wait 0.5, 5 s, wait 1, 5 s
    assert script.times == pytest.approx([0, 5.5, 11.5])
    assert result.elapsed_ms == pytest.approx(16_500, abs=5)


def test_model_attempts_are_capped_at_25_seconds_and_the_shared_deadline() -> None:
    script = Script(hang)
    result = model(script)
    assert summary(result) == ("TIMEOUT", 3)
    assert script.times == pytest.approx([0, 25.5, 51.5])
    assert result.elapsed_ms == pytest.approx(60_000, abs=5)


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        (httpx.ReadTimeout("x"), "TIMEOUT"),
        (httpx.ConnectError("x"), "SOURCE_UNAVAILABLE"),
        (status(500), "SOURCE_UNAVAILABLE"),
        (status(502), "SOURCE_UNAVAILABLE"),
        (status(503), "SOURCE_UNAVAILABLE"),
        (status(504), "SOURCE_UNAVAILABLE"),
        (status(429), "RATE_LIMITED"),
    ],
)
def test_transient_faults_get_two_retries(fault: httpx.Response | Exception, code: str) -> None:
    script = Script(fault, fault, ok())
    assert summary(market(script)) == ("SYNTHETIC_OK", 3)
    assert script.times == pytest.approx([0, 0.5, 1.5])

    script = Script(fault, fault, fault, ok())
    assert summary(market(script)) == (code, 3)
    assert len(script.requests) == 3


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (status(401), "CREDENTIAL_REJECTED"),
        (status(403), "CREDENTIAL_REJECTED"),
        (status(400), "REQUEST_REJECTED"),
        (status(404), "REQUEST_REJECTED"),
        (status(422), "REQUEST_REJECTED"),
        (status(501), "REQUEST_REJECTED"),
        (status(204), "REQUEST_REJECTED"),
        (status(302, Location="https://elsewhere.invalid/"), "REQUEST_REJECTED"),
        (httpx.Response(200, json={}), "INVALID_OUTPUT"),
        # Covers malformed HTTP as well as an early close, so it is not assumed transient.
        (httpx.RemoteProtocolError("x"), "PROVIDER_ERROR"),
        (RuntimeError("x"), "PROVIDER_ERROR"),
    ],
)
def test_permanent_faults_are_not_retried(response: httpx.Response | Exception, code: str) -> None:
    script = Script(response, ok())
    assert summary(market(script)) == (code, 1)
    assert len(script.requests) == 1


def test_retry_after_is_honoured_and_jitter_added() -> None:
    script = Script(status(429, Retry_After="7"), ok())
    assert summary(market(script, jitter=lambda: 0.2)) == ("SYNTHETIC_OK", 2)
    assert script.times == pytest.approx([0, 7.2])


@pytest.mark.parametrize(
    "value", ["60", "999999999", "9" * 5000, "Wed, 07 Jan 2026 12:00:00 GMT", "-1", "\u00b2"]
)
def test_retry_after_beyond_the_deadline_or_unreadable_stops(value: str) -> None:
    response = httpx.Response(429, headers=[(b"Retry-After", value.encode())])
    script = Script(response, ok())
    result = market(script)
    assert summary(result) == ("RATE_LIMITED", 1)
    assert result.elapsed_ms == 0


def test_retry_after_just_inside_the_deadline_is_waited() -> None:
    script = Script(status(503, Retry_After="59"), ok())
    assert summary(market(script)) == ("SYNTHETIC_OK", 2)


def test_oversized_bodies_stop_early_and_close() -> None:
    sent = 0
    closed = False

    class Oversized(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            nonlocal sent
            # Finite, so a missing size check fails instead of filling memory.
            for _ in range(10):
                sent += 64 * 1024
                yield b" " * 64 * 1024

        async def aclose(self) -> None:
            nonlocal closed
            closed = True

    assert summary(market(Script(httpx.Response(200, stream=Oversized())))) == (
        "RESPONSE_TOO_LARGE",
        1,
    )
    assert sent == 5 * 64 * 1024
    assert closed


def test_cancellation_propagates() -> None:
    async def cancel() -> None:
        task = asyncio.create_task(
            probe_market(connected("upstox"), httpx.MockTransport(Script(hang)), as_of=AS_OF)
        )
        await asyncio.sleep(1)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        run(cancel())


# Market data


def test_prices_stay_exact() -> None:
    raw = json.dumps(series()).replace('"1500.10"', "1500.10").replace('"1510"', "1510")
    bar = parse_series(loads(raw), AS_OF).bars[0]
    assert (bar.open, bar.high) == ("1500.10", "1510")
    assert loads("0.1") == Decimal("0.1")


BAD_SERIES: dict[str, Callable[[dict[str, Any]], object]] = {
    "extra field": lambda s: s.update(note="x"),
    "wrong instrument": lambda s: s.update(instrument_id="I2"),
    "wrong symbol": lambda s: s.update(symbol="OTHER"),
    "wrong exchange": lambda s: s.update(exchange="BSE"),
    "wrong interval": lambda s: s.update(interval="1m"),
    "wrong currency": lambda s: s.update(currency="USD"),
    "wrong basis": lambda s: s.update(adjustment_basis="split_adjusted"),
    "missing exchange": lambda s: s.pop("exchange"),
    "missing interval": lambda s: s.pop("interval"),
    "missing currency": lambda s: s.pop("currency"),
    "missing basis": lambda s: s.pop("adjustment_basis"),
    "no bars": lambda s: s.update(bars=[]),
    "too many bars": lambda s: s.update(bars=s["bars"] * 501),
    "unordered": lambda s: s["bars"].reverse(),
    "duplicate": lambda s: s["bars"].append(s["bars"][-1]),
    "same instant, other offset": lambda s: s["bars"][1].update(
        observed_at="2026-11-12T10:00:00+00:00"
    ),
}
BAD_BARS: dict[str, dict[str, object]] = {
    "open above high": {"open": "1511"},
    "open below low": {"open": "1490"},
    "close above high": {"close": "1511"},
    "close below low": {"close": "1490"},
    "high below low": {"high": "1489"},
    "float price": {"open": 1500.1},
    "boolean price": {"open": True},
    "zero price": {"low": "0"},
    "negative price": {"low": "-1"},
    "exponent price": {"high": "1.6e3"},
    "null price": {"open": None},
    "negative volume": {"volume": -1},
    "fractional volume": {"volume": 1.5},
    "text volume": {"volume": "100"},
    "naive time": {"observed_at": "2026-11-16T15:30:00"},
    "not a time": {"observed_at": "yesterday"},
    "available before observed": {"available_at": "2026-11-16T09:59:59+00:00"},
    "future bar": {
        "observed_at": "2026-11-18T03:00:01+00:00",
        "available_at": "2026-11-18T03:00:01+00:00",
    },
    "published after the cut-off": {"available_at": "2026-11-18T03:00:01+00:00"},
    "extra field": {"vwap": "1"},
}


@pytest.mark.parametrize("name", BAD_SERIES)
def test_malformed_series_is_rejected_once(name: str) -> None:
    payload = series()
    BAD_SERIES[name](payload)
    assert summary(market(Script(httpx.Response(200, json=payload), ok()))) == ("INVALID_OUTPUT", 1)


@pytest.mark.parametrize("name", BAD_BARS)
def test_malformed_bar_is_rejected(name: str) -> None:
    payload = series()
    payload["bars"][1].update(BAD_BARS[name])
    # Direct, because loads turns every JSON number into an exact value first.
    with pytest.raises(ValueError):
        parse_series(payload, AS_OF)


@pytest.mark.parametrize("field", ["observed_at", "available_at", "open", "volume"])
def test_missing_bar_field_is_rejected(field: str) -> None:
    payload = series()
    del payload["bars"][0][field]
    with pytest.raises(ValueError):
        parse_series(payload, AS_OF)


def test_availability_at_the_cut_off_is_accepted() -> None:
    payload = series()
    payload["bars"][1]["available_at"] = "2026-11-18T08:30:00+05:30"
    assert len(parse_series(payload, AS_OF).bars) == 3


@pytest.mark.parametrize("name", BAD_WINDOWS)
def test_bars_must_match_the_requested_window(name: str) -> None:
    bars, code = BAD_WINDOWS[name]
    script = Script(httpx.Response(200, json=series() | {"bars": bars}), ok())
    assert summary(market(script, as_of=WINDOW_AS_OF)) == (code, 1)
    assert summary(market(Script(ok()), as_of=WINDOW_AS_OF)) == ("SYNTHETIC_OK", 1)


def test_the_last_session_counts_from_the_moment_it_is_available() -> None:
    published = datetime.fromisoformat("2026-11-17T15:31:00+05:30")
    assert market(Script(ok()), as_of=published).code == "SYNTHETIC_OK"
    early = published - timedelta(seconds=1)
    assert market(Script(ok()), as_of=early).code == "INVALID_OUTPUT"


def test_the_age_limit_is_inclusive() -> None:
    limit = datetime.fromisoformat("2026-11-20T15:30:00+05:30")
    assert market(Script(ok()), as_of=limit).code == "SYNTHETIC_OK"
    late = limit + timedelta(seconds=1)
    assert summary(market(Script(ok(), ok()), as_of=late)) == ("STALE_DATA", 1)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>",
        b"\xff\xfe\xff",
        b"[" * 100_000,
        b'{"a": NaN}',
        b'{"a": 1e99999999999999999999}',
        b'{"a": ' + b"9" * 5000 + b"}",
        json.dumps(series()).replace('"INR"', '"USD", "currency": "INR"').encode(),
    ],
)
def test_hostile_json_is_invalid_output(body: bytes) -> None:
    assert summary(market(Script(httpx.Response(200, content=body)))) == ("INVALID_OUTPUT", 1)


# Model


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (completion("Sure, I will read the bars."), "INVALID_OUTPUT"),
        (completion(f"```json\n{json.dumps(selection())}\n```"), "INVALID_OUTPUT"),
        (completion(json.dumps(selection())[:-5]), "INVALID_OUTPUT"),
        (completion(selection() | {"reason": "x"}), "INVALID_OUTPUT"),
        (completion([selection()]), "INVALID_OUTPUT"),
        (completion({"tool": "read_bars"}), "INVALID_OUTPUT"),
        (completion(selection()) | {"id": "x"}, "INVALID_OUTPUT"),
        (completion(selection()) | {"model": "other"}, "INVALID_OUTPUT"),
        (completion(selection()) | {"choices": []}, "INVALID_OUTPUT"),
        (completion(selection(), "tool_calls"), "INVALID_OUTPUT"),
        (completion(selection(), "length"), "OUTPUT_TRUNCATED"),
        (completion(selection("place_order")), "TOOL_DENIED"),
        (completion(selection("READ_BARS")), "TOOL_DENIED"),
        (completion(selection(url="https://x.invalid")), "INVALID_ARGUMENT"),
        (completion(selection(instrument_ref="I2")), "INVALID_ARGUMENT"),
        (completion({"tool": "read_bars", "arguments": {}}), "INVALID_ARGUMENT"),
        (completion(selection("read_actions")), "INVALID_ARGUMENT"),
    ],
)
def test_invalid_model_output_is_rejected_once(body: dict[str, Any], code: str) -> None:
    valid = httpx.Response(200, json=completion(selection()))
    assert summary(model(Script(httpx.Response(200, json=body), valid))) == (code, 1)


def test_second_allowlisted_tool_is_accepted() -> None:
    body = completion(
        {"tool": "read_actions", "arguments": {"instrument_ref": "I1", "window_ref": "W1"}}
    )
    assert summary(model(Script(httpx.Response(200, json=body)))) == ("SYNTHETIC_OK", 1)


# Redaction


def test_canaries_reach_no_sink(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    canary = "CANARY-provider"
    headers = {"X-Echo": canary, "Location": f"https://{canary}.invalid/?q={canary}"}
    faults: list[httpx.Response | Exception] = [
        httpx.Response(401, headers=headers, text=canary),
        httpx.Response(302, headers=headers),
        httpx.Response(429, headers={"Retry-After": canary}),
        httpx.Response(200, headers=headers, json=series() | {canary: canary}),
        httpx.Response(200, headers=headers, text=canary),
        httpx.Response(200, json=completion(selection(canary))),
        httpx.Response(200, json=completion(selection(**{canary: canary}))),
        httpx.ReadTimeout(canary),
        httpx.ConnectError(canary),
        RuntimeError(canary),
    ]
    for fault in faults:
        for probe in (market, model):
            result = probe(Script(fault))
            assert result.code != "SYNTHETIC_OK"
            assert "CANARY" not in repr(result) + str(result) + result.model_dump_json()

    async def interrupted() -> None:
        async def echo() -> httpx.Response:
            raise RuntimeError(canary)

        transport = httpx.MockTransport(Script(httpx.ReadTimeout(canary), hang, echo))
        task = asyncio.create_task(probe_market(connected("upstox"), transport, as_of=AS_OF))
        await asyncio.sleep(3)
        task.cancel()
        await task

    try:
        run(interrupted())
    except asyncio.CancelledError as error:
        assert "CANARY" not in "".join(traceback.format_exception(error))
        assert error.__context__ is None or "CANARY" not in str(error.__context__)
    else:
        raise AssertionError("cancellation was swallowed")
    output = capsys.readouterr()
    assert "CANARY" not in caplog.text + output.out + output.err
