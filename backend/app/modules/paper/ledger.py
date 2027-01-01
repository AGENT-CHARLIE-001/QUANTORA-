"""The account lock, and the proof that cash, orders, fills and positions agree."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.common import IST
from app.core.errors import ApiError
from app.db import models as m


def new_id(prefix: str) -> str:
    """Only letters, digits and _, because a report cites these IDs in Source.ref."""
    return f"{prefix}_{uuid4().hex}"


def ist(value: datetime) -> str:
    return value.astimezone(IST).isoformat()


async def lock_account(session: AsyncSession, account_id: str) -> m.Account:
    """Take this before any other changing row, and read everything else after it.

    FOR NO KEY UPDATE, because a reserved receipt already holds a KEY SHARE lock on the account.
    Two commands that both asked for FOR UPDATE would deadlock.
    """
    return (
        await session.scalars(
            select(m.Account)
            .where(m.Account.account_id == account_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
    ).one()


# ponytail: reads the whole history of the account on every command. Keep running totals if an
# account ever holds many thousands of orders.
_RECONCILED = text("""
SELECT a.cash = a.opening_cash
        + coalesce((SELECT sum(l.cash_delta) FROM ledger l WHERE l.account_id = a.account_id), 0)
    AND NOT EXISTS (
        SELECT FROM paper_orders o WHERE o.account_id = a.account_id AND (
            SELECT coalesce(sum(f.quantity), 0) <> o.quantity
                OR (o.origin <> 'seed' AND count(*) <> 1)
            FROM fills f WHERE f.account_id = o.account_id AND f.order_id = o.order_id))
    AND NOT EXISTS (
        SELECT FROM fills f WHERE f.account_id = a.account_id
            AND NOT EXISTS (SELECT FROM ledger l WHERE l.fill_id = f.fill_id))
    AND NOT EXISTS (
        SELECT FROM positions p WHERE p.account_id = a.account_id AND p.open_qty <> (
            SELECT coalesce(sum(CASE o.side WHEN 'buy' THEN o.quantity ELSE -o.quantity END), 0)
            FROM paper_orders o WHERE o.account_id = p.account_id AND o.trade_id = p.trade_id))
FROM accounts a WHERE a.account_id = :account_id
""")


async def require_reconciled(session: AsyncSession, account_id: str) -> None:
    """The schema accepts each of these differences (I-6), so the transaction must not."""
    await session.flush()
    if not await session.scalar(_RECONCILED, {"account_id": account_id}):
        raise ApiError(reason="unreconciled")
