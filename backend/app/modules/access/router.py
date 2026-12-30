"""POST /auth/token and GET /health, with everything they need. P2-07 mounts them."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.contracts.common import Health, Login, Token
from app.core import limits
from app.core.errors import Unavailable
from app.core.http import contract_router
from app.core.settings import Settings
from app.db.engine import create_engine, session_factory
from app.modules.access.service import LIFETIME, Access, normalise

READY_SECONDS = 3

router = contract_router()


@asynccontextmanager
async def resources(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Use inside the application's lifespan. Sets sessions, limits and authenticator on state."""
    engine = create_engine()
    redis = limits.connect(settings.redis_url)
    app.state.sessions = session_factory(engine)
    app.state.limits = limits.Limits(redis, settings.redis_prefix)
    app.state.authenticator = access = Access(app.state.sessions, settings.jwt_signing_key)
    try:
        yield
    finally:
        access.close()
        await redis.aclose()
        await engine.dispose()


@router.post("/auth/token")
async def create_token(command: Login, request: Request) -> Token:
    source = request.client.host if request.client else "unknown"
    # Before the lookup, so that a known and an unknown login are counted alike.
    await request.app.state.limits.login(source, normalise(command.login))
    token = await request.app.state.authenticator.login(command.login, command.password)
    return Token(access_token=token, token_type="Bearer", expires_in=LIFETIME)


@router.get("/health")
async def health(request: Request) -> Health:
    try:
        async with asyncio.timeout(READY_SECONDS):
            async with request.app.state.sessions() as session:
                await session.execute(text("SELECT 1"))
            await request.app.state.limits.ready()
    except (SQLAlchemyError, OSError, TimeoutError):
        raise Unavailable(reason="readiness") from None
    return Health(status="ready")
