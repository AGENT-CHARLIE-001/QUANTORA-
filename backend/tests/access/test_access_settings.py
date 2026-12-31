"""Startup refuses unsafe settings and names them without showing a value."""

import pytest

from app.core.settings import Settings

GOOD = {
    "ALLOWED_ORIGIN": "http://127.0.0.1:5173",
    "REDIS_URL": "redis://redis:6379/0",
    "REDIS_PREFIX": "test:",
    "JWT_SIGNING_KEY": "ab" * 32,
    "QUANTORA_MODE": "offline_replay",
}


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in GOOD.items():
        monkeypatch.setenv(name, value)


def test_valid_settings_hide_their_secrets() -> None:
    settings = Settings.load()
    assert settings.allowed_origin == GOOD["ALLOWED_ORIGIN"]
    assert GOOD["JWT_SIGNING_KEY"] not in repr(settings)
    assert GOOD["REDIS_URL"] not in repr(settings)


@pytest.mark.parametrize(
    "origin",
    ["https://quantora.example", "http://localhost:80", "http://[::1]:5173"],
)
def test_one_exact_origin_is_accepted(monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    monkeypatch.setenv("ALLOWED_ORIGIN", origin)
    assert Settings.load().allowed_origin == origin


BAD = [
    ("ALLOWED_ORIGIN", value)
    for value in (
        "",
        " ",
        "*",
        "null",
        "http://*",
        "http://a.example,http://b.example",
        "http://a.example http://b.example",
        "http://a.example/",
        "http://a.example/path",
        "http://a.example?x=canary",
        "http://user:canary@a.example",
        "http://A.example",
        "http://a.example:port",
        "ftp://a.example",
        "a.example",
    )
]
BAD += [("REDIS_PREFIX", ""), ("REDIS_PREFIX", "canary with space"), ("REDIS_URL", "http://canary")]
BAD += [
    ("JWT_SIGNING_KEY", value)
    for value in ("", "a" * 63, "canary" * 20, "a" * 64 + "\n", " " + "a" * 64)
]
BAD += [
    ("QUANTORA_MODE", value)
    for value in ("", "connected_evaluation", "personal_live", "canary", "OFFLINE_REPLAY")
]


@pytest.mark.parametrize(("name", "value"), BAD)
def test_unsafe_setting_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError) as refused:
        Settings.load()
    assert str(refused.value) == f"missing or invalid setting: {name}"


def test_every_missing_setting_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in GOOD:
        monkeypatch.delenv(name)
    with pytest.raises(RuntimeError) as refused:
        Settings.load()
    assert all(name in str(refused.value) for name in GOOD)
