"""Server settings from the process environment. A refused value is named, never shown."""

import os
import re
from dataclasses import dataclass, field
from typing import Self
from urllib.parse import urlsplit


def _is_origin(value: str) -> bool:
    """One scheme, host and optional port, spelt as a browser sends it."""
    try:
        url = urlsplit(value)
        port = f":{url.port}" if url.port is not None else ""
    except ValueError:
        return False
    host = url.hostname or ""
    return (
        url.scheme in ("http", "https")
        and re.fullmatch(r"[a-z0-9.-]+|[0-9a-f:]+", host) is not None
        and value == f"{url.scheme}://{f'[{host}]' if ':' in host else host}{port}"
    )


@dataclass(frozen=True, slots=True)
class Settings:
    allowed_origin: str
    redis_url: str = field(repr=False)
    redis_prefix: str
    jwt_signing_key: str = field(repr=False)

    @classmethod
    def load(cls) -> Self:
        """Raise one error that names every setting to correct."""
        values = {
            name: os.environ.get(name, "")
            for name in (
                "ALLOWED_ORIGIN",
                "REDIS_URL",
                "REDIS_PREFIX",
                "JWT_SIGNING_KEY",
                "QUANTORA_MODE",
            )
        }
        valid = {
            "ALLOWED_ORIGIN": _is_origin(values["ALLOWED_ORIGIN"]),
            "REDIS_URL": values["REDIS_URL"].startswith(("redis://", "rediss://")),
            "REDIS_PREFIX": re.fullmatch(r"[!-~]+", values["REDIS_PREFIX"]),
            # 256 bits. PyJWT itself accepts a shorter key.
            "JWT_SIGNING_KEY": re.fullmatch(r"[0-9a-fA-F]{64,}", values["JWT_SIGNING_KEY"]),
            # No other mode is authorised (GAP-M11).
            "QUANTORA_MODE": values["QUANTORA_MODE"] == "offline_replay",
        }
        if wrong := [name for name, accepted in valid.items() if not accepted]:
            raise RuntimeError(f"missing or invalid setting: {', '.join(wrong)}")
        return cls(
            allowed_origin=values["ALLOWED_ORIGIN"],
            redis_url=values["REDIS_URL"],
            redis_prefix=values["REDIS_PREFIX"],
            jwt_signing_key=values["JWT_SIGNING_KEY"],
        )
