"""Request quotas in Redis. A counter that cannot be written refuses the request."""

import hashlib
import time
from urllib.parse import quote

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.core.errors import RateLimited, Unavailable

WINDOW = 60
LOGINS = 5
INVESTIGATIONS = 10


def connect(url: str) -> Redis:
    # No automatic retry, because repeating an increment would count one request twice.
    client: Redis = Redis.from_url(
        url, socket_timeout=1, socket_connect_timeout=1, retry=Retry(NoBackoff(), 0)
    )
    return client


class Limits:
    """Fixed windows of one minute, so up to twice the limit can pass around a window edge."""

    def __init__(self, redis: Redis, prefix: str) -> None:
        self.redis, self.prefix = redis, prefix

    async def _count(self, family: str, limit: int) -> None:
        window, elapsed = divmod(int(time.time()), WINDOW)
        key = f"{self.prefix}q:v1:{family}:{window}"
        try:
            async with self.redis.pipeline(transaction=True) as both:
                both.incr(key)
                both.expire(key, WINDOW)
                count, _ = await both.execute()
        except (RedisError, OSError, TimeoutError):
            raise Unavailable(reason="limiter") from None
        if count > limit:
            raise RateLimited(retry_after=WINDOW - elapsed, reason=family.split(":")[0])

    async def login(self, source: str, login: str) -> None:
        """Per source and login name.

        Behind the Compose proxy every client has the proxy's address, so a limit per source alone
        would let one person lock out everybody.
        """
        digest = hashlib.sha256(login.encode()).hexdigest()
        await self._count(f"login:{quote(source, safe='')}:{digest}", LOGINS)

    async def investigation(self, principal_id: str) -> None:
        """Call once per new investigation, after the command is validated and before a job."""
        await self._count(f"limit:{quote(principal_id, safe='')}:investigations", INVESTIGATIONS)

    async def ready(self) -> None:
        """A full Redis still answers PING, so prove that a counter can be written."""
        await self._count("limit:health:ready", 10**9)
