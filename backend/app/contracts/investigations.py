"""Investigation commands, lifecycle envelopes and report-local references."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, RootModel, model_validator

from .common import (
    Array,
    DateRange,
    Day,
    Error,
    Id,
    Instant,
    Money,
    Positive,
    Price,
    Question,
    Segment,
    Text,
    Wire,
    Workflow,
)
from .portfolio import Fill

TerminalStatus = Literal["completed", "partial", "failed", "cancelled"]
References = Annotated[Array[Id], Field(min_length=1)]
Selection = Annotated[Array[Id], Field(min_length=1, max_length=100)]


class AutopsyInput(Wire):
    benchmark: Id | None = None
    hypothetical: bool | None = None


class StrategyInput(DateRange):
    rule_id: Id | None = None


class BehaviourInput(DateRange):
    segment: Segment | None = None


class ClaimInput(Wire):
    claim: Question | None = None
    symbol: Id | None = None
    claims: Annotated[Array[Question], Field(min_length=1, max_length=5)] | None = None

    @model_validator(mode="after")
    def single_form(self) -> Self:
        if self.claim and self.claims:
            raise ValueError("use one claim representation")
        return self


class GuardInput(Wire):
    instrument_id: Id | None = None
    entry: Price
    quantity: Positive
    segment: Segment
    stop: Money


class Inputs(Wire):
    """The workflow key discriminates the input type, including for multi-intent jobs."""

    F01: AutopsyInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F02: StrategyInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F03: BehaviourInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F04: ClaimInput | None = Field(default=None, exclude_if=lambda v: v is None)
    F05: GuardInput | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def supplied_inputs(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set
        ):
            raise ValueError("provide a typed input for each selected key")
        return self


class InvestigationCommand(Wire):
    question: Question | None = None
    workflows: Annotated[Array[Workflow], Field(min_length=1, max_length=5)] | None = None
    trade_ids: Selection | None = None
    instrument_id: Id | None = None
    as_of: Instant | None = None
    thread_id: Id | None = None
    inputs: Inputs | None = None

    @model_validator(mode="after")
    def context(self) -> Self:
        if not self.workflows and not self.question:
            raise ValueError("question or explicit workflows required")
        if self.workflows:
            selected = set(self.workflows)
            if len(selected) != len(self.workflows):
                raise ValueError("duplicate workflow")
            if self.inputs and self.inputs.model_fields_set - selected:
                raise ValueError("inputs for unselected workflow")
            if (
                "F04" in selected
                and not self.question
                and not (
                    self.inputs
                    and self.inputs.F04
                    and (self.inputs.F04.claim or self.inputs.F04.claims)
                )
            ):
                raise ValueError("claim required")
            if "F05" in selected and not (
                self.inputs
                and self.inputs.F05
                and (self.instrument_id or self.inputs.F05.instrument_id)
            ):
                raise ValueError("typed proposal required")
            # Resolve ambiguous references in the authorised context, never pick one here.
            if selected & {"F01", "F02"} and not (
                self.trade_ids
                or self.thread_id
                or self.question
                or (self.inputs and self.inputs.F02)
            ):
                raise ValueError("trade context required")
        return self


class InvestigationPath(Wire):
    id: Id


class Revision(Wire):
    investigation_id: Id
    revision: Positive


class Job(Revision):
    thread_id: Id
    trace_id: Id


class Accepted(Job):
    status: Literal["queued"]
    stream_url: Annotated[str, Field(pattern=r"^/api/v1/investigations/[A-Za-z0-9_-]+/events$")]

    @model_validator(mode="after")
    def same_stream(self) -> Self:
        if self.stream_url != f"/api/v1/investigations/{self.investigation_id}/events":
            raise ValueError("stream does not match investigation")
        return self


class CancelResult(Revision):
    status: TerminalStatus


class Clarification(Wire):
    field: Literal[
        "trade_id",
        "instrument_id",
        "instrument",
        "symbol",
        "as_of",
        "from_date",
        "to_date",
        "quantity",
        "entry",
        "stop",
        "segment",
        "claim",
        "workflow",
    ]
    question: Question


class Reply(Wire):
    expected_revision: Positive


class ReferenceReply(Reply):
    field: Literal["trade_id", "instrument_id", "instrument", "symbol"]
    value: Id


class DayReply(Reply):
    field: Literal["from_date", "to_date"]
    value: Day


class InstantReply(Reply):
    field: Literal["as_of"]
    value: Instant


class QuantityReply(Reply):
    field: Literal["quantity"]
    value: Positive


class PriceReply(Reply):
    field: Literal["entry", "stop"]
    value: Price


class SegmentReply(Reply):
    field: Literal["segment"]
    value: Segment


class ClaimReply(Reply):
    field: Literal["claim"]
    value: Question


class WorkflowReply(Reply):
    field: Literal["workflow"]
    value: Workflow


class ClarifyCommand(
    RootModel[
        Annotated[
            ReferenceReply
            | DayReply
            | InstantReply
            | QuantityReply
            | PriceReply
            | SegmentReply
            | ClaimReply
            | WorkflowReply,
            Field(discriminator="field"),
        ]
    ]
):
    pass


class State(Job):
    mode: Literal["offline_replay", "connected_evaluation"]
    as_of: Instant
    workflows: Annotated[Array[Workflow], Field(max_length=5)]

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(set(self.workflows)) != len(self.workflows):
            raise ValueError("duplicate workflow")
        return self


class Active(State):
    status: Literal["queued", "running"]
    current_stage: Text | None = None


class Paused(State):
    status: Literal["needs_clarification"]
    clarification: Clarification


class Failed(State):
    status: Literal["failed"]
    error: Error


class Cancelled(State):
    status: Literal["cancelled"]


class Plan(Wire):
    stop: Price | None
    max_risk: Price
    rule_version: Positive


class Source(Wire):
    id: Id
    ref: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")]
    at: Instant
    available_at: Instant | None = None
    purpose: Literal["decision", "outcome"] | None = None
    details: Fill | Plan | None = None


class MonetaryFinding(Wire):
    kind: Id
    inr: Money
    evidence: References


class Observation(Wire):
    kind: Id
    observed: Text | None
    evidence: Array[Id]
    verdict: (
        Literal[
            "supported",
            "contradicted",
            "insufficient evidence",
            "conflicting evidence",
            "unverifiable",
            "pass",
            "violation",
            "unknown",
            "compliant",
            "incomplete",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def supported(self) -> Self:
        if self.kind in {"gross_pnl", "planned_risk", "limit_excess", "loss_beyond_plan"}:
            raise ValueError("monetary finding requires INR")
        if not self.evidence and (
            self.observed is not None
            or self.verdict
            not in {"insufficient evidence", "unverifiable", "unknown", "incomplete"}
        ):
            raise ValueError("observation requires evidence")
        return self


class Report(State):
    status: Literal["completed", "partial"]
    findings: Array[MonetaryFinding | Observation]
    sources: Array[Source]
    limitations: Array[Text]

    @model_validator(mode="after")
    def references(self) -> Self:
        if self.status == "partial" and not self.limitations:
            raise ValueError("partial report must identify missing work")
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError("duplicate source id")
        cutoff = datetime.fromisoformat(self.as_of)
        for s in self.sources:
            if any(datetime.fromisoformat(t) > cutoff for t in (s.at, s.available_at) if t):
                raise ValueError("source outside investigation cutoff")
            if isinstance(s.details, Fill) and datetime.fromisoformat(
                s.details.executed_at
            ) != datetime.fromisoformat(s.at):
                raise ValueError("fill and source time mismatch")
        for finding in self.findings:
            if not set(finding.evidence) <= ids:
                raise ValueError("unknown report citation")
        return self


class Investigation(
    RootModel[
        Annotated[Active | Paused | Failed | Cancelled | Report, Field(discriminator="status")]
    ]
):
    pass
