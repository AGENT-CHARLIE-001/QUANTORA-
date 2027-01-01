"""Start, run and read one investigation from stored rows. No model, graph, tool or provider.

P3-07 removes this path. Until then the job runs as a task of the process that accepted it. After a
crash or restart nobody resumes it, and the first read after its deadline fails it.
"""

import asyncio
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.contracts import investigations as wire
from app.contracts.routes import PREFIX
from app.core.clock import instant
from app.core.errors import Forbidden, Invalid, NotFound, Unavailable, describe
from app.core.http import Account
from app.core.limits import Limits
from app.db import models as m
from app.modules.investigations import records, report, store

# Seconds for reading and calculating. The rest of the 60 is for recording a failure.
WORK, RECORD = 50, 8
# The workflows that read the portfolio.
OWN_DATA = {"F01", "F02", "F03", "F05"}

Sessions = async_sessionmaker[AsyncSession]
_log = structlog.get_logger("quantora.investigations")
_running: set[asyncio.Task[None]] = set()


async def start(
    sessions: Sessions, limits: Limits, account: Account, command: wire.InvestigationCommand
) -> wire.Accepted:
    """Checks in the order of the W04 ruling: 422, 403, 404, 429. Then the job is stored."""
    as_of = account.replay_at if command.as_of is None else instant(command.as_of)
    if as_of > account.replay_at:
        raise Invalid(fields=[("as_of", "out_of_range")])
    if OWN_DATA & set(command.workflows or ()) and "portfolio:read" not in account.scopes:
        raise Forbidden(reason="scope")
    async with sessions() as session:
        await _require_owned(session, account, command)
    await limits.investigation(account.principal_id)
    job = store.Job(
        investigation_id=store.new_id("inv"),
        thread_id=command.thread_id or store.new_id("th"),
        trace_id=store.new_id("tr"),
        account_id=account.account_id,
        dataset_id=account.dataset_id,
        as_of=as_of,
    )
    async with sessions.begin() as session:
        await store.create(session, job, command, new_thread=command.thread_id is None)
    # A request cut off between the commit and here leaves a job that never runs and only expires.
    task = asyncio.create_task(run(sessions, job, command))
    _running.add(task)  # The event loop keeps only a weak reference.
    task.add_done_callback(_running.discard)
    return wire.Accepted(
        investigation_id=job.investigation_id,
        thread_id=job.thread_id,
        trace_id=job.trace_id,
        revision=1,
        status="queued",
        stream_url=f"{PREFIX}/investigations/{job.investigation_id}/events",
    )


async def _require_owned(
    session: AsyncSession, account: Account, command: wire.InvestigationCommand
) -> None:
    """Foreign and unknown IDs give the same 404."""
    if command.thread_id is not None:
        thread = select(m.Thread.thread_id).where(
            m.Thread.thread_id == command.thread_id, m.Thread.account_id == account.account_id
        )
        if await session.scalar(thread) is None:
            raise NotFound
    if command.trade_ids is None:
        return
    p = m.Position
    found = await session.execute(
        select(p.trade_id, p.instrument_id)
        .join(m.Account, m.Account.account_id == p.account_id)
        .where(
            p.account_id == account.account_id,
            m.Account.dataset_id == account.dataset_id,
            p.trade_id.in_(command.trade_ids),
        )
    )
    instruments = {row.trade_id: row.instrument_id for row in found}
    if set(instruments) != set(command.trade_ids):
        raise NotFound
    # Beside F04 or F05 the field belongs to them.
    if (
        command.instrument_id is not None
        and not {"F04", "F05"} & set(command.workflows or ())
        and set(instruments.values()) != {command.instrument_id}
    ):
        raise Invalid(fields=[("instrument_id", "conflict")])


async def run(sessions: Sessions, job: store.Job, command: wire.InvestigationCommand) -> None:
    owner = store.new_id("run")
    try:
        async with asyncio.timeout(WORK):
            async with sessions.begin() as session:
                if not await store.start(session, job, owner):
                    return
            outcome = await _investigate(sessions, job, command)
            if isinstance(outcome, wire.Report):
                async with sessions.begin() as session:
                    await store.finish(session, job, owner, outcome)
                return
    except TimeoutError as error:
        outcome = "DEADLINE_EXCEEDED"
        _note(job, outcome, error)
    except Exception as error:
        outcome = "INTERNAL"
        _note(job, outcome, error)
    try:
        async with asyncio.timeout(RECORD), sessions.begin() as session:
            await store.fail(session, job, owner, outcome)
    except Exception as error:  # The next read after the deadline ends the job.
        _note(job, outcome, error)


async def _investigate(
    sessions: Sessions, job: store.Job, command: wire.InvestigationCommand
) -> wire.Report | str:
    wanted = report.selection(command)
    found, too_many = None, False
    if wanted is not None:
        try:
            async with sessions() as session:
                await session.connection(
                    execution_options={
                        "isolation_level": "REPEATABLE READ",
                        "postgresql_readonly": True,
                    }
                )
                found = await records.load(
                    session,
                    account_id=job.account_id,
                    dataset_id=job.dataset_id,
                    as_of=job.as_of,
                    wanted=wanted,
                )
        except records.TooManyTrades:
            too_many = True
        except (SQLAlchemyError, OSError) as error:
            _note(job, "SOURCE_UNAVAILABLE", error)
            return "SOURCE_UNAVAILABLE"
    # Up to 100 trades with 20 closes each, so keep the event loop free. It has no side effects.
    return await asyncio.to_thread(report.build, job, command, found, too_many=too_many)


def _note(job: store.Job, code: str, error: Exception) -> None:
    _log.error(
        "investigation_failed",
        investigation_id=job.investigation_id,
        trace_id=job.trace_id,
        code=code,
        **describe(error),
    )


async def read(sessions: Sessions, account: Account, investigation_id: str) -> wire.Investigation:
    """A job past its deadline is failed first. If that cannot be stored the answer is 503, never
    the old status."""
    row = await _row(sessions, account, investigation_id)
    if row.late:
        job = store.Job(
            investigation_id=row.Investigation.investigation_id,
            thread_id=row.Investigation.thread_id,
            trace_id=row.Investigation.trace_id,
            account_id=account.account_id,
            dataset_id=account.dataset_id,
            as_of=row.Investigation.as_of,
        )
        try:
            async with sessions.begin() as session:
                # False means that another request or the run itself ended the job first.
                await store.expire(session, job)
        except SQLAlchemyError as error:
            _note(job, "DEADLINE_EXCEEDED", error)
            raise Unavailable(reason="database") from None
        row = await _row(sessions, account, investigation_id)
        if row.late:
            raise Unavailable(reason="database")
    if row.body is not None:
        return wire.Investigation.model_validate(row.body)
    found = row.Investigation
    state: dict[str, Any] = {
        "investigation_id": found.investigation_id,
        "thread_id": found.thread_id,
        "trace_id": found.trace_id,
        "revision": found.revision,
        "status": found.status,
        "mode": found.mode,
        "as_of": records.india(found.as_of),
        "workflows": found.workflows,
    }
    if found.error is not None:
        state["error"] = found.error | {"trace_id": found.trace_id}
    return wire.Investigation.model_validate(state)


async def _row(sessions: Sessions, account: Account, investigation_id: str) -> Any:
    j = m.Investigation
    late = j.status.in_(("queued", "running")) & (j.deadline_at <= func.clock_timestamp())
    query = (
        select(j, m.Report.body, func.coalesce(late, False).label("late"))
        .outerjoin(
            m.Report,
            (m.Report.investigation_id == j.investigation_id)
            & (m.Report.account_id == j.account_id),
        )
        .where(
            j.investigation_id == investigation_id,
            j.account_id == account.account_id,
            j.dataset_id == account.dataset_id,
        )
    )
    async with sessions() as session:
        row = (await session.execute(query)).first()
    if row is None:
        raise NotFound
    return row
