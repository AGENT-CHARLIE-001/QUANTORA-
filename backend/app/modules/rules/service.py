"""POST /rules, and the stored rule version in force at an instant."""

from datetime import datetime

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.investigations import Source
from app.contracts.portfolio import RuleCommand, RuleConfig, RuleVersion
from app.core.clock import instant
from app.core.errors import Conflict, Invalid
from app.db import models as m
from app.modules.paper.ledger import ist, lock_account, new_id
from app.modules.rules.versions import CitedRule


async def effective(session: AsyncSession, *, account_id: str, at: datetime) -> CitedRule | None:
    r = m.RuleVersion
    row = await session.scalar(
        select(r)
        .where(r.account_id == account_id, r.effective_at <= at)
        .order_by(r.effective_at.desc())
        .limit(1)
    )
    if row is None:
        return None
    since = ist(row.effective_at)
    return CitedRule(
        source=Source(id=row.rule_id, ref=row.rule_id, at=since),
        rule=RuleVersion(
            rule_id=row.rule_id,
            version=row.version,
            effective_at=since,
            config=RuleConfig.model_validate(row.config),
        ),
    )


async def create_version(
    session: AsyncSession, *, account_id: str, command: RuleCommand
) -> RuleVersion:
    account = await lock_account(session, account_id)
    r = m.RuleVersion
    newest = await session.scalar(
        select(r).where(r.account_id == account_id).order_by(r.version.desc()).limit(1)
    )
    # The version goes first. A command sent twice must give 409, although its time then equals
    # the newest one.
    if newest is None or newest.version != command.expected_version:
        raise Conflict
    starts = instant(command.effective_at)
    if starts <= max(account.replay_at, newest.effective_at):
        raise Invalid(fields=[("effective_at", "out_of_range")])
    version = RuleVersion(
        rule_id=new_id("rule"),
        version=newest.version + 1,
        effective_at=ist(starts),
        config=command.config,
    )
    await session.execute(
        insert(r).values(
            rule_id=version.rule_id,
            account_id=account_id,
            version=version.version,
            effective_at=starts,
            config=command.config.model_dump(),
        )
    )
    account.revision += 1
    return version
