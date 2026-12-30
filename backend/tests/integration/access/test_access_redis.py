"""Redis as Compose configures it. A full server must refuse a quota write, never forget one."""

import os
import secrets

import pytest
from redis import Redis
from redis.exceptions import OutOfMemoryError

LIMITS = {"maxmemory": "268435456", "maxmemory-policy": "noeviction"}


def test_full_redis_refuses_writes_and_keeps_every_counter() -> None:
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    assert redis.config_get(*LIMITS) == LIMITS
    key = f"{os.environ['REDIS_PREFIX']}q:v1:limit:test-{secrets.token_hex(6)}"
    redis.set(key, 5, ex=60)
    try:
        redis.config_set("maxmemory", 1)  # Full at once, without writing 256 MB.
        with pytest.raises(OutOfMemoryError):
            redis.incr(key)
        with pytest.raises(OutOfMemoryError):
            redis.set(f"{key}:new", 1, ex=60)
        assert redis.get(key) == "5"
    finally:
        redis.config_set("maxmemory", LIMITS["maxmemory"])
        redis.delete(key)
