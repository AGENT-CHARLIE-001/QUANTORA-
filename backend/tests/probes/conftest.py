"""Fail any probe test that tries to leave the machine."""

import asyncio
import socket
import sys
from collections.abc import Iterator
from typing import Any, NoReturn

import pytest

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def egress(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Record attempts as well as raising, because probes turn exceptions into codes."""
    attempts: list[str] = []

    def deny(what: str) -> NoReturn:
        attempts.append(what)
        raise OSError("network blocked in probe tests")

    for name in ("connect", "connect_ex", "sendto"):
        real = getattr(socket.socket, name)

        def guarded(self: socket.socket, *args: Any, _real: Any = real, _name: str = name) -> Any:
            address = args[-1]
            if isinstance(address, tuple) and address[0] not in _LOOPBACK:
                deny(_name)
            return _real(self, *args)

        monkeypatch.setattr(socket.socket, name, guarded)
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        lookup = getattr(socket, name)

        def resolve(
            host: Any, *args: Any, _real: Any = lookup, _name: str = name, **kw: Any
        ) -> Any:
            if host not in _LOOPBACK:
                deny(_name)
            return _real(host, *args, **kw)

        monkeypatch.setattr(socket, name, resolve)
    if sys.platform == "win32":
        # The default Windows loop connects through IOCP and skips socket.connect.
        overlapped = asyncio.ProactorEventLoop.sock_connect

        async def sock_connect(self: Any, sock: socket.socket, address: Any) -> None:
            if address[0] not in _LOOPBACK:
                deny("sock_connect")
            await overlapped(self, sock, address)

        monkeypatch.setattr(asyncio.ProactorEventLoop, "sock_connect", sock_connect)
    yield attempts
    assert not attempts, f"external network attempted: {attempts}"
