"""Pydantic models for the Conductor UI API.

Reuses conductor/schemas.py types (TaskDAG, Defect, NodeStatus) directly
rather than redefining them — see server/API.md "Data shapes".
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from conductor.schemas import TaskDAG, Defect, NodeStatus

__all__ = [
    "NodeStatus",
    "RunStatus",
    "Attribution",
    "Review",
    "NodeResult",
    "NodeState",
    "LedgerDefect",
    "Event",
    "ValidationBlock",
    "RunRecord",
    "RunSummary",
    "CreateRunRequest",
    "AttachDagRequest",
    "ReviewRequest",
    "ApproveRequest",
    "RequestChangesRequest",
    "ResultRequest",
    "IntegrationRequest",
    "AttributionRequest",
]


class RunStatus(str, Enum):
    awaiting_plan = "awaiting_plan"
    plan_invalid = "plan_invalid"
    awaiting_review = "awaiting_review"
    changes_requested = "changes_requested"
    approved = "approved"
    dispatching = "dispatching"
    integrating = "integrating"
    landed = "landed"
    failed = "failed"


class Attribution(str, Enum):
    planner = "planner"
    harness = "harness"


class Review(BaseModel):
    decision: str  # "approved" | "changes_requested"
    note: str = ""
    at: str


class NodeResult(BaseModel):
    """Server-side verification result. Never a solver's own claim."""
    passed: bool
    tail: str
    at: str


class NodeState(BaseModel):
    status: NodeStatus = NodeStatus.planned
    review: Optional[Review] = None
    result: Optional[NodeResult] = None


class LedgerDefect(Defect):
    """A Defect plus honest-attribution bookkeeping (invariant 4)."""
    attribution: Attribution
    round: int


class Event(BaseModel):
    ts: str
    type: str
    message: str
    node_id: Optional[str] = None


class ValidationBlock(BaseModel):
    """Last validator pass (structural V2-V7)."""
    defects: list[Defect] = Field(default_factory=list)


class RunRecord(BaseModel):
    id: str
    goal: str
    repo: str
    status: RunStatus
    created_at: str
    updated_at: str
    dag: Optional[TaskDAG] = None
    validation: Optional[ValidationBlock] = None
    waves: Optional[list[list[str]]] = None
    node_states: dict[str, NodeState] = Field(default_factory=dict)
    defects: list[LedgerDefect] = Field(default_factory=list)
    plan_review: Optional[Review] = None
    integration: Optional[NodeResult] = None
    events: list[Event] = Field(default_factory=list)


class RunSummary(BaseModel):
    id: str
    goal: str
    repo: str
    status: RunStatus
    created_at: str
    updated_at: str
    node_count: int
    approved_nodes: int
    defect_counts: dict[str, int]
    attribution_counts: dict[str, int]


# ------------------------------------------------------------- request bodies
class CreateRunRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    goal: str
    repo: str
    dag: Union[dict, str, None] = None
    recorded_defects: Optional[list[LedgerDefect]] = None
    # "validate" shadows a BaseModel attribute name in pydantic v2 (emits a
    # warning); alias it so the wire format still matches API.md exactly.
    validate_: bool = Field(default=True, alias="validate")


class AttachDagRequest(BaseModel):
    dag: Union[dict, str]


class ReviewRequest(BaseModel):
    decision: Literal["approved", "changes_requested"]
    note: str = ""


class ApproveRequest(BaseModel):
    note: str = ""


class RequestChangesRequest(BaseModel):
    note: str


class ResultRequest(BaseModel):
    passed: bool
    tail: str


class IntegrationRequest(BaseModel):
    passed: bool
    tail: str


class AttributionRequest(BaseModel):
    attribution: Attribution
