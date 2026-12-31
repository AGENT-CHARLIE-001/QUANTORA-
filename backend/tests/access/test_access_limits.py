"""Quotas against a silent Redis, and the cost and bound of password checks. Offline."""

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from threading import Barrier, Event
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from argon2 import PasswordHasher, extract_parameters
from pydantic import SecretStr

from app.core.errors import Unauthenticated, Unavailable
from app.core.limits import Limits, connect
from app.modules.access import service, setup

PASSWORD = SecretStr("canary-password-3d70")


@asynccontextmanager
async def silent_redis(answers: int) -> AsyncIterator[tuple[Limits, list[bytes]]]:
    """Accepts connections, answers that many times and then only listens."""
    received: list[bytes] = []

    async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        left = answers
        while data := await reader.read(65536):
            received.append(data)
            if left:
                left -= 1
                writer.write(b"+OK\r\n" * data.count(b"*"))
        writer.close()

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    redis = connect(f"redis://127.0.0.1:{server.sockets[0].getsockname()[1]}/0?protocol=2")
    options = redis.connection_pool.connection_kwargs
    # The code must set a limit of its own. Shorten it only after checking that.
    assert 0 < options["socket_timeout"] <= 1
    options["socket_timeout"] = 0.05
    try:
        yield Limits(redis, "test:"), received
    finally:
        await redis.aclose()
        server.close()


@pytest.mark.parametrize("answers", [0, 1], ids=["never answers", "stops after the handshake"])
@pytest.mark.parametrize(
    "count",
    [
        lambda limits: limits.login("10.0.0.7", "a"),
        lambda limits: limits.investigation("p"),
        lambda limits: limits.ready(),
    ],
    ids=["login", "investigation", "ready"],
)
def test_a_silent_redis_refuses(
    count: Callable[[Limits], Coroutine[Any, Any, None]], answers: int
) -> None:
    async def main() -> None:
        async with silent_redis(answers) as (limits, received):
            with pytest.raises(Unavailable) as refused:
                async with asyncio.timeout(10):  # Only ends a test that would hang.
                    await count(limits)
            assert (refused.value.status, refused.value.reason) == (503, "limiter")
            assert received
            assert (b"INCR" in b"".join(received)) == bool(answers)

    asyncio.run(main())


def access(monkeypatch: pytest.MonkeyPatch, row: object) -> service.Access:
    """The real sign-in with one stored row instead of a database."""

    async def first(self: service.Access, query: object) -> object:
        return row

    monkeypatch.setattr(service.Access, "_first", first)
    return service.Access(Mock(), "ab" * 32)


def test_an_unknown_login_costs_the_same_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    """The time then says nothing about whether a login exists."""
    connection = Mock()
    connection.execute.return_value.rowcount = 1
    setup.set_password(connection, "a")
    stored = connection.execute.call_args.args[0].compile().params["password_hash"]
    checked = []

    def verify(self: service.Access, stored: str, password: str) -> bool:
        checked.append(extract_parameters(stored))
        return False

    monkeypatch.setattr(service.Access, "_verify", verify)
    unknown = access(monkeypatch, None)
    with pytest.raises(Unauthenticated):
        asyncio.run(unknown.login("nobody", PASSWORD))
    unknown.close()
    assert checked == [extract_parameters(stored)]


@pytest.mark.parametrize("ending", ["error", "cancelled"])
def test_a_password_check_always_gives_its_place_back(
    monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    stored = PasswordHasher().hash(PASSWORD.get_secret_value())
    row = SimpleNamespace(principal_id="p", password_hash=stored, token_version=1, active=True)
    running, release = Barrier(service.HASHES + 1), Event()

    def failing(stored: str, password: str) -> bool:
        if ending == "error":
            raise MemoryError
        running.wait(10)
        return release.wait(30)

    async def main() -> None:
        own = access(monkeypatch, row)
        with monkeypatch.context() as patch:
            patch.setattr(own, "_verify", failing)
            tasks = [asyncio.create_task(own.login("a", PASSWORD)) for _ in range(service.HASHES)]
            if ending == "cancelled":
                await asyncio.to_thread(running.wait, 10)
                for task in tasks:
                    task.cancel()
            ended = await asyncio.gather(*tasks, return_exceptions=True)
            expected = MemoryError if ending == "error" else asyncio.CancelledError
            assert [type(error) for error in ended] == [expected] * service.HASHES
            release.set()
        # Enough for a slow machine. A place that never comes back still fails.
        monkeypatch.setattr(service, "HASH_WAIT", 10)
        assert await own.login("a", PASSWORD)
        own.close()

    asyncio.run(main())
