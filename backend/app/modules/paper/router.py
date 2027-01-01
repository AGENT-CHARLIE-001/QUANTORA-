"""The portfolio, rule and paper routes. P2-07 mounts them.

Each handler runs one transaction and answers only after its commit. A 503 or a lost answer never
proves that nothing was stored. For an order or a clock move, the same key gives the stored answer.
"""

from typing import Annotated

from fastapi import Query, Request

from app.contracts.paper import Advance, Advanced, Confirm, Preview, PreviewCommand, Receipt
from app.contracts.portfolio import (
    Portfolio,
    PortfolioQuery,
    RuleCommand,
    RuleVersion,
    TradePage,
    TradesQuery,
)
from app.core.http import CurrentAccount, contract_router
from app.modules.paper import commands, reads
from app.modules.rules.service import create_version

router = contract_router()
# Several statements of one answer must see the same account.
SNAPSHOT = {"isolation_level": "REPEATABLE READ"}


@router.get("/portfolio")
async def get_portfolio(
    query: Annotated[PortfolioQuery, Query()], account: CurrentAccount, request: Request
) -> Portfolio:
    async with request.app.state.sessions.begin() as session:
        await session.connection(execution_options=SNAPSHOT)
        return await reads.portfolio(session, account_id=account.account_id, query=query)


@router.get("/trades")
async def get_trades(
    query: Annotated[TradesQuery, Query()], account: CurrentAccount, request: Request
) -> TradePage:
    async with request.app.state.sessions.begin() as session:
        await session.connection(execution_options=SNAPSHOT)
        return await reads.trades(
            session,
            account_id=account.account_id,
            principal_id=account.principal_id,
            query=query,
        )


@router.post("/rules")
async def post_rules(
    command: RuleCommand, account: CurrentAccount, request: Request
) -> RuleVersion:
    async with request.app.state.sessions.begin() as session:
        return await create_version(session, account_id=account.account_id, command=command)


@router.post("/paper/previews")
async def post_preview(
    command: PreviewCommand, account: CurrentAccount, request: Request
) -> Preview:
    async with request.app.state.sessions.begin() as session:
        return await commands.preview(session, account, command)


@router.post("/paper/orders")
async def post_order(command: Confirm, account: CurrentAccount, request: Request) -> Receipt:
    async with request.app.state.sessions.begin() as session:
        return await commands.confirm(session, account, request.headers["Idempotency-Key"], command)


@router.post("/paper/advance")
async def post_advance(command: Advance, account: CurrentAccount, request: Request) -> Advanced:
    async with request.app.state.sessions.begin() as session:
        return await commands.advance(session, account, request.headers["Idempotency-Key"], command)
