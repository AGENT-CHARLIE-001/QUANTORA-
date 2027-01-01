"""POST /investigations and GET /investigations/{id}. P2-07 mounts them.

They need sessions and limits on app.state, as modules.access.router.resources sets them.
"""

from typing import Annotated

from fastapi import Path, Request

from app.contracts.common import Id
from app.contracts.investigations import Accepted, Investigation, InvestigationCommand
from app.core.http import CurrentAccount, contract_router
from app.modules.investigations import service

router = contract_router()


@router.post("/investigations")
async def start(
    command: InvestigationCommand, account: CurrentAccount, request: Request
) -> Accepted:
    state = request.app.state
    return await service.start(state.sessions, state.limits, account, command)


@router.get("/investigations/{id}")
async def read(
    id: Annotated[Id, Path()], account: CurrentAccount, request: Request
) -> Investigation:
    return await service.read(request.app.state.sessions, account, id)
