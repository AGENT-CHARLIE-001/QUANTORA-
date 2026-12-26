import asyncio
import json
import os
import socket
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from scripts.probes.__main__ import main
from scripts.probes.gate import PROVIDERS, Diagnostic, Provider, gate
from scripts.probes.rest import probe_market, probe_model
from tests.probes.probe_support import ACCESS, AS_OF, SECRET, Script, connected, run, series

TRACING = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGFUSE_TRACING_ENABLED",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ("QUANTORA_MODE", *TRACING, *(n for pair in ACCESS.values() for n in pair)):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "argv", ["probes"])
    return monkeypatch


@pytest.mark.parametrize("provider", PROVIDERS)
def test_gate_order_and_positive_control(provider: Provider) -> None:
    permission, credential = ACCESS[provider]
    env = connected(provider)
    granted = gate(provider, env)
    assert isinstance(granted, SecretStr) and granted.get_secret_value() == SECRET
    assert SECRET not in repr(granted)

    # Break everything, then repair one check at a time. Each code proves the order.
    env = {"QUANTORA_MODE": "live", "LANGSMITH_TRACING": "true"}
    assert gate(provider, env) == "MODE_UNKNOWN"
    assert gate(provider, env | {"QUANTORA_MODE": "offline_replay"}) == "MODE_OFFLINE"
    env["QUANTORA_MODE"] = "connected_evaluation"
    assert gate(provider, env) == "PERMISSION_MISSING"
    env[permission] = "true"
    assert gate(provider, env) == "CREDENTIAL_MISSING"
    env[credential] = SECRET
    assert gate(provider, env) == "TELEMETRY_ENABLED"
    env["LANGSMITH_TRACING"] = "false"
    assert isinstance(gate(provider, env), SecretStr)


def test_offline_is_the_default_and_beats_full_configuration() -> None:
    env = connected("upstox")
    del env["QUANTORA_MODE"]
    assert gate("upstox", env) == "MODE_OFFLINE"


@pytest.mark.parametrize("mode", ["", "live", "Connected_Evaluation", " connected_evaluation"])
def test_unknown_modes_are_denied(mode: str) -> None:
    assert gate("nvidia", connected("nvidia") | {"QUANTORA_MODE": mode}) == "MODE_UNKNOWN"


@pytest.mark.parametrize("value", ["", "false", "1", "TRUE", "yes"])
def test_permission_must_be_exact(value: str) -> None:
    env = connected("nvidia") | {ACCESS["nvidia"][0]: value}
    assert gate("nvidia", env) == "PERMISSION_MISSING"


def test_permission_for_one_provider_does_not_cover_another() -> None:
    assert gate("upstox", connected("nvidia")) == "PERMISSION_MISSING"


@pytest.mark.parametrize("value", ["", " ", "two words", "line\nbreak", "caf\u00e9"])
def test_unusable_credentials_count_as_missing(value: str) -> None:
    env = connected("nvidia") | {ACCESS["nvidia"][1]: value}
    assert gate("nvidia", env) == "CREDENTIAL_MISSING"


@pytest.mark.parametrize("name", TRACING)
@pytest.mark.parametrize("value", ["true", "TRUE", "1", ""])
def test_any_tracing_flag_that_is_not_off_denies(name: str, value: str) -> None:
    assert gate("nvidia", connected("nvidia") | {name: value}) == "TELEMETRY_ENABLED"


@pytest.mark.parametrize(
    "change",
    [
        {"QUANTORA_MODE": "offline_replay"},
        {"QUANTORA_MODE": "live"},
        {"QUANTORA_PROBE_NVIDIA_PERMITTED": "", "QUANTORA_PROBE_UPSTOX_PERMITTED": ""},
        {"NVIDIA_API_KEY": "", "UPSTOX_ACCESS_TOKEN": ""},
        {"LANGFUSE_TRACING_ENABLED": "true"},
    ],
)
def test_denied_rest_probes_never_touch_the_transport(change: dict[str, str]) -> None:
    script = Script(httpx.Response(200))
    transport = httpx.MockTransport(script)
    env = connected("nvidia") | connected("upstox") | change
    for result in (
        run(probe_market(env, transport, as_of=AS_OF)),
        run(probe_model(env, transport)),
    ):
        assert result.code not in ("SYNTHETIC_OK", "INVALID_OUTPUT")
        assert result.attempts == 0
        assert result.model_dump()["evidence"] == "synthetic_offline"
    assert script.requests == []


@pytest.mark.parametrize(
    "field", [{"schema_fingerprint": "free text"}, {"code": "free text"}, {"detail": "x"}]
)
def test_the_record_has_no_field_for_free_text(field: dict[str, str]) -> None:
    valid = {"provider": "nvidia", "code": "SYNTHETIC_OK", "schema_fingerprint": "a" * 64}
    assert Diagnostic.model_validate(valid).code == "SYNTHETIC_OK"
    with pytest.raises(ValidationError):
        Diagnostic.model_validate(valid | field)


@pytest.mark.parametrize("unset", [True, False])
@pytest.mark.parametrize("defaults", [True, False])
def test_no_dump_option_drops_the_marker(unset: bool, defaults: bool) -> None:
    def probe(response: httpx.Response, env: dict[str, str]) -> Diagnostic:
        return run(probe_market(env, httpx.MockTransport(Script(response)), as_of=AS_OF))

    env = connected("upstox")
    for result, code in (
        (probe(httpx.Response(200, json=series()), env), "SYNTHETIC_OK"),
        (probe(httpx.Response(401), env), "CREDENTIAL_REJECTED"),
        (probe(httpx.Response(200), {}), "MODE_OFFLINE"),
    ):
        python = result.model_dump(exclude_unset=unset, exclude_defaults=defaults)
        text = result.model_dump_json(exclude_unset=unset, exclude_defaults=defaults)
        for record in (python, json.loads(text)):
            assert (record["evidence"], record["code"]) == ("synthetic_offline", code)
        assert Diagnostic.model_validate(python) == result


@pytest.mark.parametrize("value", ["connected", "", None])
def test_the_synthetic_marker_cannot_be_changed(value: object) -> None:
    valid = {"provider": "nvidia", "code": "MODE_OFFLINE"}
    record = Diagnostic.model_validate(valid)
    assert record.evidence == "synthetic_offline"
    with pytest.raises(ValidationError):
        Diagnostic.model_validate(valid | {"evidence": value})
    with pytest.raises(ValidationError):
        record.evidence = value  # type: ignore[assignment]


def test_a_live_transport_is_refused() -> None:
    live = httpx.AsyncHTTPTransport()
    assert run(probe_market(connected("upstox"), live, as_of=AS_OF)).code == "LIVE_TRANSPORT_DENIED"
    assert run(probe_model(connected("nvidia"), live)).code == "LIVE_TRANSPORT_DENIED"


def test_command_offline_record(
    clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main()
    record = json.loads(capsys.readouterr().out)
    assert record == {
        "evidence": "synthetic_offline",
        "live_capability": "unverified",
        "providers": [
            {"evidence": "synthetic_offline", "provider": p, "code": "MODE_OFFLINE"}
            for p in PROVIDERS
        ],
        "telemetry": "off",
    }


def test_command_reports_telemetry_enabled_offline(
    clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_env.setenv("LANGCHAIN_TRACING_V2", "true")
    main()
    assert json.loads(capsys.readouterr().out)["telemetry"] == "TELEMETRY_ENABLED"


def test_command_reports_eligibility_without_the_credential_or_a_live_claim(
    clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, value in connected("upstox").items():
        clean_env.setenv(name, value)
    main()
    output = capsys.readouterr()
    record = json.loads(output.out)
    assert {r["provider"]: r["code"] for r in record["providers"]} == {
        "nvidia": "PERMISSION_MISSING",
        "upstox": "ELIGIBLE_UNVERIFIED",
        "nse_mcp": "PERMISSION_MISSING",
    }
    assert all(r["evidence"] == "synthetic_offline" for r in record["providers"])
    assert record["live_capability"] == "unverified"
    assert SECRET not in output.out + output.err


def test_command_has_no_options(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setattr(sys, "argv", ["probes", "--live"])
    with pytest.raises(SystemExit, match="takes no options"):
        main()


def test_no_exporter_is_loaded() -> None:
    """A fresh interpreter, so other suites cannot hide or cause an import."""
    code = (
        "import sys, scripts.probes.__main__ as m, scripts.probes.rest, scripts.probes.mcp_probe\n"
        "m.main()\n"
        "print([n for n in sys.modules if n.startswith(('langsmith', 'langfuse',"
        " 'opentelemetry.sdk', 'opentelemetry.exporter'))])"
    )
    env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "HOME")}
    done = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=Path(__file__).parents[2],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    record, loaded = done.stdout.splitlines()
    assert json.loads(record)["telemetry"] == "off"
    assert loaded == "[]"
    assert find_spec("langfuse") is None


def test_network_guard_trips(egress: list[str]) -> None:
    with socket.socket() as client:
        with pytest.raises(OSError, match="blocked"):
            client.connect(("192.0.2.1", 443))
        with pytest.raises(OSError, match="blocked"):
            client.connect_ex(("192.0.2.1", 443))
    with pytest.raises(OSError, match="blocked"):
        socket.getaddrinfo("provider.invalid", 443)

    async def live(url: str) -> None:
        async with httpx.AsyncClient(trust_env=False) as client:
            await client.get(url)

    # The platform's own loop, once by name and once by address.
    for url in ("http://provider.invalid", "http://192.0.2.1"):
        with pytest.raises(httpx.ConnectError):
            asyncio.run(live(url))
    assert egress[:3] == ["connect", "connect_ex", "getaddrinfo"]
    assert len(egress) == 5
    egress.clear()

    # Loopback stays available because Windows event loops need it.
    with socket.socket() as server, socket.socket() as client:
        server.bind(("127.0.0.1", 0))
        server.listen()
        client.connect(server.getsockname())
