"""Declarative API_CONTRACTS v1 inventory. No endpoint registration or I/O."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from . import investigations as jobs
from . import market, paper, portfolio
from .common import (
    AuthHeaders,
    Health,
    Login,
    Scope,
    StreamHeaders,
    Token,
    WriteHeaders,
)
from .events import Event

PREFIX = "/api/v1"
PORTFOLIO_WORKFLOWS = frozenset({"F01", "F02", "F03", "F05"})


@dataclass(frozen=True, slots=True)
class Route:
    method: Literal["GET", "POST"]
    path: str
    scope: Scope | None
    status: int
    response: type[BaseModel]
    body: type[BaseModel] | None = None
    query: type[BaseModel] | None = None
    params: type[BaseModel] | None = None
    headers: type[AuthHeaders] | None = AuthHeaders
    media_type: str = "application/json"


ROUTES = (
    Route("GET", "/health", None, 200, Health, headers=None),
    Route("POST", "/auth/token", None, 200, Token, Login, headers=None),
    Route(
        "GET",
        "/portfolio",
        "portfolio:read",
        200,
        portfolio.Portfolio,
        query=portfolio.PortfolioQuery,
    ),
    Route(
        "GET", "/trades", "portfolio:read", 200, portfolio.TradePage, query=portfolio.TradesQuery
    ),
    Route("POST", "/rules", "rules:write", 201, portfolio.RuleVersion, portfolio.RuleCommand),
    Route("POST", "/paper/previews", "paper:preview", 200, paper.Preview, paper.PreviewCommand),
    Route(
        "POST",
        "/paper/orders",
        "paper:confirm",
        201,
        paper.Receipt,
        paper.Confirm,
        headers=WriteHeaders,
    ),
    Route(
        "POST",
        "/paper/advance",
        "paper:advance",
        200,
        paper.Advanced,
        paper.Advance,
        headers=WriteHeaders,
    ),
    Route(
        "POST",
        "/investigations",
        "investigations:run",
        202,
        jobs.Accepted,
        jobs.InvestigationCommand,
    ),
    Route(
        "GET",
        "/investigations/{id}",
        "investigations:read",
        200,
        jobs.Investigation,
        params=jobs.InvestigationPath,
    ),
    Route(
        "GET",
        "/investigations/{id}/events",
        "investigations:read",
        200,
        Event,
        params=jobs.InvestigationPath,
        headers=StreamHeaders,
        media_type="text/event-stream",
    ),
    Route(
        "POST",
        "/investigations/{id}/clarify",
        "investigations:run",
        202,
        jobs.Accepted,
        jobs.ClarifyCommand,
        params=jobs.InvestigationPath,
    ),
    Route(
        "POST",
        "/investigations/{id}/cancel",
        "investigations:run",
        200,
        jobs.CancelResult,
        params=jobs.InvestigationPath,
    ),
    Route(
        "GET",
        "/market/instruments",
        "portfolio:read",
        200,
        market.InstrumentList,
        query=market.InstrumentsQuery,
    ),
    Route(
        "GET",
        "/market/candles",
        "portfolio:read",
        200,
        market.Candles,
        query=market.CandlesQuery,
    ),
)
