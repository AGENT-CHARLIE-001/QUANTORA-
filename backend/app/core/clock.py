"""Three clocks that must not be mixed.

Server time judges credentials and expiry. The account's replay_at judges market data and comes with
the caller. Elapsed time uses time.monotonic, which a corrected system clock cannot move.
"""

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)


def instant(value: str) -> datetime:
    """A contract Instant for the database. PostgreSQL refuses the text of offsets past 15:59."""
    return datetime.fromisoformat(value).astimezone(UTC)
