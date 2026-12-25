"""SSE frame fields. Data is JSON. Heartbeats are comments without event IDs."""

from typing import Annotated, Literal

from pydantic import Field, RootModel

from .common import Count, Id, Positive, Wire, Workflow
from .investigations import Clarification, FindingNotice, TerminalStatus


class QueuedData(Wire):
    investigation_id: Id


class StartedData(Wire):
    workflow: Workflow


class ToolData(Wire):
    tool: Literal[
        "read_trades",
        "read_plans",
        "read_risk_snapshot",
        "resolve_instrument",
        "read_bars",
        "read_actions",
        "reconstruct",
        "evaluate_strategy",
        "compare_groups",
        "verify_claims",
        "evaluate_risk",
    ]
    outcome: Literal[
        "ok",
        "tool_denied",
        "invalid_argument",
        "scope_mismatch",
        "source_unavailable",
        "stale_data",
        "conflicting_evidence",
        "invalid_output",
        "budget_exhausted",
        "timeout",
        "cancelled",
    ]
    elapsed_ms: Count


class FindingData(FindingNotice):
    """A safe projection. Do not stream values or provider content."""

    workflow: Workflow | None = Field(default=None, exclude_if=lambda v: v is None)


class PauseData(Clarification):
    revision: Positive


class TerminalData(QueuedData):
    status: TerminalStatus


class Frame(Wire):
    id: Positive


class Queued(Frame):
    event: Literal["queued"]
    data: QueuedData


class Started(Frame):
    event: Literal["workflow_started"]
    data: StartedData


class Tool(Frame):
    event: Literal["tool_completed"]
    data: ToolData


class Finding(Frame):
    event: Literal["finding"]
    data: FindingData


class Pause(Frame):
    event: Literal["needs_clarification"]
    data: PauseData


class Terminal(Frame):
    event: Literal["terminal"]
    data: TerminalData


class Event(
    RootModel[
        Annotated[
            Queued | Started | Tool | Finding | Pause | Terminal, Field(discriminator="event")
        ]
    ]
):
    pass
