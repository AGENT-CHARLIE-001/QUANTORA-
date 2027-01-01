"""The stored job and its transitions: queued, running, then completed, partial or failed.

Each transition locks the row before it checks status, lease and deadline. An UPDATE that waited for
a lock does not check its condition again when the holder changed nothing, so on its own it could
pass the deadline too late. Time is always clock_timestamp(), because now() stands still from the
start of the transaction. Terminal rows never change.

This path has one lease per job, written with running and never renewed. Renewal, takeover and the
worker that also ends jobs nobody reads belong to P3-02.
"""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts import investigations as wire
from app.core.clock import instant
from app.db import models as m

CONTRACT = "1.0.0-draft.6"
MODE: Literal["offline_replay"] = "offline_replay"
LIFETIME = timedelta(seconds=60)
J = m.Investigation

# code: message, retryable. Fixed texts only, never one from an exception.
FAILURES = {
    "SOURCE_UNAVAILABLE": (
        "The trade records could not be read. Start a new investigation later.",
        True,
    ),
    "DEADLINE_EXCEEDED": (
        "The investigation did not finish in time. Start a new investigation.",
        True,
    ),
    "WORKFLOW_UNAVAILABLE": (
        "This version can only review one closed trade (F01) and check trades against their own"
        " rules (F02).",
        False,
    ),
    "SELECTION_REQUIRED": (
        "Name one trade for F01. For F02 name up to 100 trades or a date range that holds no more.",
        False,
    ),
    "NO_VERIFIED_RESULT": (
        "The stored records did not allow a verified result for any selected trade.",
        False,
    ),
    "INTERNAL": ("Something went wrong. Quote the trace ID when you report it.", False),
}


@dataclass(frozen=True, slots=True)
class Job:
    investigation_id: str
    thread_id: str
    trace_id: str
    account_id: str
    dataset_id: str
    as_of: datetime


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(16)}"


def _mine(job: Job) -> tuple[ColumnElement[bool], ...]:
    return (
        J.investigation_id == job.investigation_id,
        J.account_id == job.account_id,
        J.dataset_id == job.dataset_id,
    )


async def create(
    session: AsyncSession, job: Job, command: wire.InvestigationCommand, *, new_thread: bool
) -> None:
    thread = {"account_id": job.account_id, "thread_id": job.thread_id}
    if new_thread:
        await session.execute(insert(m.Thread).values(**thread, updated_at=func.clock_timestamp()))
    else:
        await session.execute(
            update(m.Thread).filter_by(**thread).values(updated_at=func.clock_timestamp())
        )
    await session.execute(
        insert(J).values(
            **thread,
            investigation_id=job.investigation_id,
            trace_id=job.trace_id,
            mode=MODE,
            dataset_id=job.dataset_id,
            as_of=job.as_of,
            status="queued",
            revision=1,
            request=command.model_dump(mode="json"),
            workflows=list(command.workflows or ()),
            versions={"contract": CONTRACT, "service": "seeded"},
            remaining_models=3,
            remaining_tools=8,
            clarifications=0,
            deadline_at=func.clock_timestamp() + LIFETIME,
            lease_epoch=0,
            last_seq=1,
        )
    )
    await _event(session, job, 1, "queued", {"investigation_id": job.investigation_id})


async def start(session: AsyncSession, job: Job, owner: str) -> bool:
    return None is not await _move(
        session,
        job,
        (J.status == "queued", J.deadline_at > func.clock_timestamp()),
        status="running",
        lease_owner=owner,
        lease_until=J.deadline_at,
        lease_epoch=J.lease_epoch + 1,
    )


async def finish(session: AsyncSession, job: Job, owner: str, report: wire.Report) -> bool:
    """The report, its evidence and the final status in the caller's one transaction."""
    held = (*_held(owner), J.deadline_at > func.clock_timestamp())
    if not await _end(session, job, held, report.status):
        return False
    own = {"account_id": job.account_id, "investigation_id": job.investigation_id}
    await session.execute(
        insert(m.Report).values(
            **own, schema_version=CONTRACT, body=report.model_dump(mode="json"), mode=MODE
        )
    )
    if report.sources:
        await session.execute(
            insert(m.Evidence), [own | _evidence(source) for source in report.sources]
        )
    return True


async def fail(session: AsyncSession, job: Job, owner: str, code: str) -> bool:
    return await _end(session, job, _held(owner), "failed", code)


async def expire(session: AsyncSession, job: Job) -> bool:
    late = (J.status.in_(("queued", "running")), J.deadline_at <= func.clock_timestamp())
    return await _end(session, job, late, "failed", "DEADLINE_EXCEEDED")


def _held(owner: str) -> tuple[ColumnElement[bool], ...]:
    # The owner is random for each run, so it also settles the epoch.
    return J.status == "running", J.lease_owner == owner


async def _end(
    session: AsyncSession,
    job: Job,
    condition: tuple[ColumnElement[bool], ...],
    status: str,
    code: str | None = None,
) -> bool:
    values: dict[str, Any] = {}
    if code is not None:
        message, retryable = FAILURES[code]
        values["error"] = {"code": code, "message": message, "retryable": retryable}
    seq = await _move(
        session,
        job,
        condition,
        status=status,
        finished_at=func.clock_timestamp(),
        lease_owner=None,
        lease_until=None,
        last_seq=J.last_seq + 1,
        **values,
    )
    if seq is None:
        return False
    data = {"investigation_id": job.investigation_id, "status": status}
    await _event(session, job, seq, "terminal", data)
    return True


async def _move(
    session: AsyncSession, job: Job, condition: tuple[ColumnElement[bool], ...], **values: Any
) -> int | None:
    """The last event number after the change, or None when the condition no longer holds."""
    await session.execute(select(J.investigation_id).where(*_mine(job)).with_for_update())
    changed = update(J).where(*_mine(job), *condition).values(revision=J.revision + 1, **values)
    return await session.scalar(changed.returning(J.last_seq))


async def _event(
    session: AsyncSession, job: Job, seq: int, kind: str, payload: dict[str, str]
) -> None:
    await session.execute(
        insert(m.InvestigationEvent).values(
            investigation_id=job.investigation_id,
            account_id=job.account_id,
            seq=seq,
            kind=kind,
            payload=payload,
        )
    )


def _evidence(source: wire.Source) -> dict[str, Any]:
    stored = source.ref.rpartition("/")[2]
    return {
        "evidence_id": source.id,
        "observation_id": stored if isinstance(source.details, wire.Bar) else None,
        "ref": source.ref,
        "source_at": instant(source.at),
        "available_at": instant(source.available_at or source.at),
        "purpose": source.purpose,
        "snapshot": source.details.model_dump(mode="json") if source.details else None,
    }
