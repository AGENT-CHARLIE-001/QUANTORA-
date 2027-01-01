"""Preview, confirm and advance. Each runs in one transaction that the caller commits.

An exception rolls back everything, the receipt reservation included. Nothing here reads a cache,
calls a model or opens a connection. Every price is a stored quote.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import structlog
from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as reserve
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts import paper as wire
from app.contracts.common import require_money
from app.contracts.investigations import GuardInput
from app.core import clock
from app.core.errors import Conflict, Invalid, NotFound
from app.core.http import Account as Caller
from app.db import models as m
from app.modules.analytics.amounts import RecordError, exact, shown, shown_if_it_fits
from app.modules.market.freshness import STORED_QUOTE_LIMIT, Calendar, Session
from app.modules.market.service import StoredQuote, _visible, latest_quote, load_calendar
from app.modules.paper.ledger import ist, lock_account, new_id, require_reconciled
from app.modules.paper.reads import judge, read_risk_snapshot
from app.modules.rules.risk import RiskSnapshot, evaluate_risk
from app.modules.rules.service import effective
from app.modules.rules.versions import CitedRule

PREVIEW_LIFETIME = timedelta(seconds=60)
Operation = Literal["paper:confirm", "paper:advance"]
Order = wire.Entry | wire.Exit
Check = dict[str, Any]

_log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Evaluation:
    status: Literal["compliant", "violation", "incomplete"]
    quote: StoredQuote | None
    rule: CitedRule | None
    checks: list[Check]


@exact
def _cash_change(side: str, quantity: int, price: str) -> Decimal:
    value = quantity * Decimal(price)
    return -value if side == "buy" else value


@exact
def _add(cash: Decimal, change: Decimal) -> Decimal:
    return cash + change


def _too_large() -> Invalid:
    return Invalid(fields=[("quantity", "out_of_range")])


def _status(checks: list[Check]) -> Literal["compliant", "violation", "incomplete"]:
    states = {check["state"] for check in checks}
    return (
        "violation"
        if "violation" in states
        else "incomplete"
        if "unknown" in states
        else "compliant"
    )


async def _evaluate(session: AsyncSession, account: m.Account, order: Order) -> Evaluation:
    """The same checks for a preview and its confirmation. The account is locked."""
    at, dataset_id = account.replay_at, account.dataset_id
    position = None
    if isinstance(order, wire.Exit):
        position = await session.scalar(
            select(m.Position).where(
                m.Position.account_id == account.account_id, m.Position.trade_id == order.trade_id
            )
        )
        if position is None:
            raise NotFound
    # The instrument of an own trade is known, also while no price of it is visible.
    if position is None or position.instrument_id != order.instrument_id:
        known = _visible(dataset_id, at).where(m.Instrument.instrument_id == order.instrument_id)
        if await session.scalar(known) is None:
            raise NotFound
    calendar = await load_calendar(session, dataset_id=dataset_id)
    quote = await latest_quote(
        session, dataset_id=dataset_id, instrument_id=order.instrument_id, now=at
    )
    fresh = quote is not None and judge(quote, calendar, at).state == "FRESH"
    price = quote.price if quote is not None and fresh else None
    if price is not None:
        try:
            require_money((order.quantity, price))
        except ValueError:
            raise _too_large() from None
    rule = await effective(session, account_id=account.account_id, at=at)
    if isinstance(order, wire.Entry):
        checks = await _entry_checks(session, account, order, price, quote, rule, calendar)
    else:
        assert position is not None
        checks = _exit_checks(account, order, position, price, calendar.phase(at))
    status = _status(checks)
    if status == "compliant" and rule is None:
        status = "incomplete"  # A stored preview must name a rule version.
    return Evaluation(status, quote, rule, checks)


def _revision(account: m.Account) -> str:
    return f"{account.account_id}-rev{account.revision}"


async def _entry_checks(
    session: AsyncSession,
    account: m.Account,
    order: wire.Entry,
    price: str | None,
    quote: StoredQuote | None,
    rule: CitedRule | None,
    calendar: Calendar,
) -> list[Check]:
    snapshot = None
    try:
        snapshot = await read_risk_snapshot(
            session,
            account_id=account.account_id,
            dataset_id=account.dataset_id,
            instrument_id=order.instrument_id,
            segment=order.segment,
            calendar=calendar,
            at=account.replay_at,
            evidence=(_revision(account),),
        )
        if price is None or quote is None:
            return _unpriced(order, rule, snapshot)
        guard = evaluate_risk(
            GuardInput(
                entry=price, quantity=order.quantity, segment=order.segment, stop=order.stop
            ),
            (quote.observation_id,),
            snapshot,
            [rule] if rule else [],
            as_of=ist(account.replay_at),
        )
    except RecordError as error:
        # Contradictory records. Refuse the entry, and say so in the log without any content.
        _log.error(
            "paper_records_refused",
            error=type(error).__name__,
            account_id=account.account_id,
            instrument_id=order.instrument_id,
        )
        return _unpriced(order, rule, snapshot)
    checks = [check.model_dump(exclude={"evidence"}) for check in guard.checks]
    _require_shown(checks, snapshot)
    return checks


def _require_shown(checks: list[Check], snapshot: RiskSnapshot) -> None:
    """With every input known, an amount is missing only because Money cannot hold it."""
    actual = {check["rule"]: check["actual"] for check in checks}
    projected = actual["planned_risk"] is not None and None not in (
        snapshot.realised_today,
        snapshot.open_risk,
    )
    equity = snapshot.equity is not None and Decimal(snapshot.equity) > 0
    exposed = equity and snapshot.exposure is not None
    if (projected and actual["projected_daily_loss"] is None) or (
        exposed and actual["exposure_pct"] is None
    ):
        raise _too_large()


def _unpriced(
    order: wire.Entry, rule: CitedRule | None, snapshot: RiskSnapshot | None
) -> list[Check]:
    """Without a usable price or readable records. A rule that needs neither can still be broken."""
    limits = rule.rule.config if rule else None
    count = None if snapshot is None or snapshot.entries is None else snapshot.entries + 1
    allowed = limits.max_entries if limits else None
    checks: list[Check] = [
        {"rule": name, "state": "unknown", "actual": actual, "threshold": threshold}
        for name, actual, threshold in (
            ("stop_below_entry", order.stop, None),
            ("planned_risk", None, limits.max_risk if limits else None),
            ("projected_daily_loss", None, limits.max_projected_daily_loss if limits else None),
            ("exposure_pct", None, limits.max_exposure_pct if limits else None),
            ("cash_required", None, snapshot.cash if snapshot else None),
        )
    ]
    state = "unknown"
    if count is not None and allowed is not None:
        state = "pass" if count <= allowed else "violation"
    checks.append({"rule": "daily_entries", "state": state, "actual": count, "threshold": allowed})
    if snapshot is not None and snapshot.active_position in ("open", "unresolved"):
        name = "existing" if snapshot.active_position == "open" else "unresolved"
        checks.append(
            {"rule": f"{name}_position", "state": "violation", "actual": True, "threshold": False}
        )
    return checks


def _exit_checks(
    account: m.Account,
    order: wire.Exit,
    position: m.Position,
    price: str | None,
    phase: Literal["open", "closed", "unknown"],
) -> list[Check]:
    """Entry limits never block an exit."""
    if price is not None:
        cash = _add(account.cash, _cash_change("sell", order.quantity, price))
        if shown_if_it_fits(cash) is None:
            raise _too_large()
    owned = position.state != "closed" and (position.instrument_id, position.segment) == (
        order.instrument_id,
        order.segment,
    )
    left = position.open_qty or None  # A closed trade has nothing to compare with.

    def check(rule: str, actual: Any, threshold: Any, passed: bool | None) -> Check:
        state = "unknown" if passed is None else "pass" if passed else "violation"
        return {"rule": rule, "state": state, "actual": actual, "threshold": threshold}

    trading = None if phase == "unknown" else phase == "open"
    return [
        check("ownership", owned, True, owned),
        check("quantity", order.quantity, left, None if left is None else order.quantity == left),
        check("session", trading, True, trading),
        check("fill_price", price, price, None if price is None else True),
    ]


async def preview(
    session: AsyncSession, caller: Caller, command: wire.PreviewCommand
) -> wire.Preview:
    # The lock gives all reads one revision. Nothing in the account changes.
    account = await lock_account(session, caller.account_id)
    order = command.root
    found = await _evaluate(session, account, order)
    quote, rule = found.quote, found.rule
    evidence = [quote.observation_id] if quote else []
    evidence += [rule.rule.rule_id] if rule else []
    answer = {
        "status": found.status,
        "preview_id": None,
        "expires_at": None,
        "replay_at": ist(account.replay_at),
        "quote": _quote(quote, account.dataset_id) if quote else None,
        "rule_version": rule.rule.version if rule else None,
        "checks": found.checks,
        "evidence": [*evidence, _revision(account)],
    }
    if found.status == "compliant":
        assert quote is not None and rule is not None
        expires = clock.now() + PREVIEW_LIFETIME
        answer |= {"preview_id": new_id("pv"), "expires_at": expires.isoformat()}
        await session.execute(
            insert(m.Preview).values(
                preview_id=answer["preview_id"],
                account_id=account.account_id,
                principal_id=caller.principal_id,
                instrument_id=order.instrument_id,
                trade_id=None if isinstance(order, wire.Entry) else order.trade_id,
                side=order.side,
                segment=order.segment,
                quantity=order.quantity,
                stop=Decimal(order.stop) if isinstance(order, wire.Entry) else None,
                rule_id=rule.rule.rule_id,
                quote_id=quote.observation_id,
                price=Decimal(quote.price),
                replay_at=account.replay_at,
                account_revision=account.revision,
                expires_at=expires,
            )
        )
    return wire.Preview.model_validate(answer)


def _quote(quote: StoredQuote, dataset_id: str) -> dict[str, str]:
    observed = quote.stamp.observed_at
    assert observed is not None
    return {
        "id": quote.observation_id,
        "price": quote.price,
        "source": dataset_id,
        "at": ist(observed),
    }


async def _reserve(
    session: AsyncSession, caller: Caller, operation: Operation, key: str, command: BaseModel
) -> Any:
    """None after reserving the key, or the stored answer of the same command.

    Call this before anything that compares state: a repeated command has changed that state
    itself. A second request with the same key waits here until the first one ends.
    """
    content = command.model_dump(mode="json")
    if isinstance(command, wire.Advance):
        content["to"] = clock.instant(command.to).isoformat()  # One instant has several spellings.
    request_hash = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
    r = m.CommandReceipt
    reserved = await session.scalar(
        reserve(r)
        .values(
            principal_id=caller.principal_id,
            operation=operation,
            idempotency_key=key,
            account_id=caller.account_id,
            request_hash=request_hash,
        )
        .on_conflict_do_nothing()
        .returning(r.idempotency_key)
    )
    if reserved is not None:
        return None
    stored = (
        await session.scalars(
            select(r).where(
                r.principal_id == caller.principal_id,
                r.account_id == caller.account_id,
                r.operation == operation,
                r.idempotency_key == key,
            )
        )
    ).one()
    if stored.request_hash != request_hash:
        raise Conflict(
            "This key was already used for another command.", code="IDEMPOTENCY_CONFLICT"
        )
    return stored.response


async def _finish(
    session: AsyncSession,
    caller: Caller,
    operation: Operation,
    key: str,
    status: int,
    answer: BaseModel,
    order_id: str | None = None,
) -> None:
    r = m.CommandReceipt
    await session.execute(
        update(r)
        .where(
            r.principal_id == caller.principal_id,
            r.operation == operation,
            r.idempotency_key == key,
        )
        .values(
            order_id=order_id,
            status_code=status,
            response=answer.model_dump(mode="json"),
            committed_at=clock.now(),
        )
    )


async def _execute(
    session: AsyncSession,
    account: m.Account,
    *,
    trade_id: str,
    side: Literal["buy", "sell"],
    quantity: int,
    price: str,
    at: datetime,
    preview_id: str | None = None,
    close_key: str | None = None,
) -> tuple[str, str]:
    """One order, its one fill, its ledger entry and the cash, all at the same instant."""
    change = _cash_change(side, quantity, price)
    cash = _add(account.cash, change)
    shown(change), shown(cash)  # Raises when Money cannot hold it. Never rounds.
    order_id, fill_id = new_id("ord"), new_id("fill")
    mine = {"account_id": account.account_id}
    await session.execute(
        insert(m.PaperOrder).values(
            **mine,
            order_id=order_id,
            trade_id=trade_id,
            preview_id=preview_id,
            side=side,
            quantity=quantity,
            origin="user" if close_key is None else "session_close",
            executed_at=at,
            auto_close_key=close_key,
        )
    )
    await session.execute(
        insert(m.Fill).values(
            **mine,
            fill_id=fill_id,
            order_id=order_id,
            provider="simulator",
            execution_id=order_id,
            quantity=quantity,
            price=Decimal(price),
            executed_at=at,
        )
    )
    await session.execute(
        insert(m.LedgerEntry).values(
            **mine, entry_id=new_id("led"), fill_id=fill_id, cash_delta=change, posted_at=at
        )
    )
    account.cash = cash
    return order_id, fill_id


def _stale() -> Conflict:
    return Conflict(
        "The price, clock, rules or account changed, or the preview expired."
        " Review a new preview before confirming.",
        code="PREVIEW_STALE",
    )


async def _still_valid(
    session: AsyncSession, account: m.Account, preview: m.Preview
) -> tuple[StoredQuote, CitedRule]:
    """Judge the stored preview again from the locked rows, or refuse it as stale."""
    if (
        preview.expires_at <= clock.now()
        or preview.account_revision != account.revision
        or preview.replay_at != account.replay_at
    ):
        raise _stale()
    fields = {
        "instrument_id": preview.instrument_id,
        "segment": preview.segment,
        "side": preview.side,
        "quantity": preview.quantity,
    }
    if preview.stop is not None:
        fields["stop"] = shown(preview.stop)
    if preview.trade_id is not None:
        fields["trade_id"] = preview.trade_id
    try:
        found = await _evaluate(session, account, wire.PreviewCommand.model_validate(fields).root)
    except (Invalid, NotFound):
        raise _stale() from None
    # The latest quote of the account's own dataset decides, so a foreign one never matches.
    if (
        found.status != "compliant"
        or found.quote is None
        or found.rule is None
        or found.quote.observation_id != preview.quote_id
        or Decimal(found.quote.price) != preview.price
        or found.rule.rule.rule_id != preview.rule_id
    ):
        raise _stale()
    return found.quote, found.rule


async def confirm(
    session: AsyncSession, caller: Caller, key: str, command: wire.Confirm
) -> wire.Receipt:
    stored = await _reserve(session, caller, "paper:confirm", key, command)
    if stored is not None:
        return wire.Receipt.model_validate(stored)
    account = await lock_account(session, caller.account_id)
    v, p = m.Preview, m.Position
    preview = await session.scalar(
        select(v)
        .where(
            v.preview_id == command.preview_id,
            v.account_id == account.account_id,
            v.principal_id == caller.principal_id,
        )
        .with_for_update(key_share=True)
    )
    if preview is None:
        raise NotFound
    position = None
    if preview.trade_id is not None:
        position = (
            await session.scalars(
                select(p)
                .where(p.account_id == account.account_id, p.trade_id == preview.trade_id)
                .with_for_update(key_share=True)
            )
        ).one()
    if preview.consumed_at is not None:
        raise Conflict("This preview was already used.", code="PREVIEW_CONSUMED")
    quote, rule = await _still_valid(session, account, preview)
    at = account.replay_at
    if position is None:
        assert preview.stop is not None
        trade_id = new_id("trd")
        await session.execute(
            insert(p).values(
                trade_id=trade_id,
                account_id=account.account_id,
                instrument_id=preview.instrument_id,
                segment=preview.segment,
                state="open",
                original_qty=preview.quantity,
                open_qty=preview.quantity,
                opened_at=at,
                origin="simulated",
            )
        )
        await session.execute(
            insert(m.PlanSnapshot).values(
                plan_id=new_id("plan"),
                account_id=account.account_id,
                trade_id=trade_id,
                rule_id=rule.rule.rule_id,
                decision_at=at,
                stop=preview.stop,
                inputs={
                    "entry": quote.price,
                    "quantity": preview.quantity,
                    "max_risk": rule.rule.config.max_risk,
                },
            )
        )
    else:
        trade_id = position.trade_id
        position.state, position.open_qty, position.closed_at = "closed", 0, at
    order_id, fill_id = await _execute(
        session,
        account,
        trade_id=trade_id,
        side="buy" if position is None else "sell",
        quantity=preview.quantity,
        price=quote.price,
        at=at,
        preview_id=preview.preview_id,
    )
    preview.consumed_at = clock.now()
    account.revision += 1
    receipt = wire.Receipt(
        order_id=order_id,
        trade_id=trade_id,
        fill_id=fill_id,
        status="filled",
        simulated=True,
        quantity=preview.quantity,
        price=quote.price,
        cash_after=shown(account.cash),
        account_revision=account.revision,
    )
    await _finish(session, caller, "paper:confirm", key, 201, receipt, order_id)
    await require_reconciled(session, account.account_id)
    return receipt


async def _closing_price(
    session: AsyncSession, account: m.Account, instrument_id: str, close: Session
) -> str | None:
    """The last quote of this session that was visible at its close, at most 60 s old then.

    judge() answers MARKET_CLOSED at the close, so the rule is applied here.
    """
    quote = await latest_quote(
        session, dataset_id=account.dataset_id, instrument_id=instrument_id, now=close.closes_at
    )
    observed = quote.stamp.observed_at if quote else None
    if quote is None or observed is None:
        return None
    usable = observed >= close.opens_at and close.closes_at - observed <= STORED_QUOTE_LIMIT
    return quote.price if usable else None


async def advance(
    session: AsyncSession, caller: Caller, key: str, command: wire.Advance
) -> wire.Advanced:
    stored = await _reserve(session, caller, "paper:advance", key, command)
    if stored is not None:
        return wire.Advanced.model_validate(stored)
    account = await lock_account(session, caller.account_id)
    to = clock.instant(command.to)
    calendar = await load_calendar(session, dataset_id=account.dataset_id)
    if to <= account.replay_at or calendar.phase(to) == "unknown":
        raise Invalid(fields=[("to", "out_of_range")])
    if command.expected_revision != account.revision:
        raise Conflict
    p = m.Position
    intraday = (
        await session.scalars(
            select(p)
            .where(p.account_id == account.account_id, p.segment == "intraday", p.state == "open")
            .order_by(p.trade_id)
            .with_for_update(key_share=True)
        )
    ).all()
    closed, unresolved = [], []
    for close in calendar.sessions:
        if not account.replay_at < close.closes_at <= to:
            continue
        for position in intraday:
            if position.state != "open":
                continue
            price = await _closing_price(session, account, position.instrument_id, close)
            if price is None:
                position.state = "unresolved"
                unresolved.append(position.trade_id)
                continue
            quantity = position.open_qty
            position.state, position.open_qty = "closed", 0
            position.closed_at = close.closes_at
            await _execute(
                session,
                account,
                trade_id=position.trade_id,
                side="sell",
                quantity=quantity,
                price=price,
                at=close.closes_at,
                close_key=f"{account.account_id}/{position.trade_id}/{close.day}",
            )
            closed.append(position.trade_id)
    account.replay_at = to
    account.revision += 1
    answer = wire.Advanced(
        replay_at=ist(to),
        account_revision=account.revision,
        auto_closed_trade_ids=tuple(closed),
        unresolved_trade_ids=tuple(unresolved),
    )
    await _finish(session, caller, "paper:advance", key, 200, answer)
    await require_reconciled(session, account.account_id)
    return answer
