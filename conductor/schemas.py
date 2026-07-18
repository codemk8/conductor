"""Conductor schemas: the task DAG a planner must emit.

The planner (a frontier model) is forced to produce THIS structure —
not prose. Everything downstream (validation, dispatch, integration)
operates on these objects.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class Interface(BaseModel):
    """A contract one node exposes and other nodes may depend on."""
    name: str = Field(description="Symbol name, e.g. 'TTLStore.purge_expired'")
    file: str = Field(description="Repo-relative path where the symbol will live")
    signature: str = Field(
        description="Full typed signature, e.g. "
        "'def purge_expired(self, now: float | None = None) -> int'"
    )
    description: str = ""


class AcceptanceTest(BaseModel):
    """An executable test that defines 'done' for a node.

    Must FAIL against the contract stubs (NotImplementedError) and PASS
    once the node is correctly implemented.
    """
    file: str = Field(description="Repo-relative path of the test file")
    code: str = Field(description="Complete runnable test file content")


class NodeStatus(str, Enum):
    planned = "planned"
    validated = "validated"
    ready = "ready"          # all deps landed
    dispatched = "dispatched"
    landed = "landed"        # node tests pass on integration branch
    failed = "failed"


class TaskNode(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,40}$")
    title: str
    spec: str = Field(description="Self-contained instructions for a solver agent")
    target_files: list[str] = Field(
        description="Repo-relative files this node is allowed to create/modify"
    )
    provides: list[Interface] = Field(default_factory=list)
    requires: list[str] = Field(
        default_factory=list,
        description="Interface names (from other nodes' `provides`) this node consumes",
    )
    depends_on: list[str] = Field(
        default_factory=list, description="Node ids that must land first"
    )
    acceptance_tests: list[AcceptanceTest]
    est_loc: int = Field(description="Planner's estimate of lines changed", ge=1)
    status: NodeStatus = NodeStatus.planned

    @field_validator("target_files")
    @classmethod
    def _no_abs_paths(cls, v: list[str]) -> list[str]:
        for p in v:
            if p.startswith("/") or ".." in p:
                raise ValueError(f"target file must be repo-relative: {p}")
        return v


class TaskDAG(BaseModel):
    goal: str
    repo: str
    nodes: list[TaskNode]
    integration_tests: list[AcceptanceTest] = Field(
        default_factory=list,
        description="System-level tests that only pass when ALL nodes compose",
    )

    def node(self, node_id: str) -> Optional[TaskNode]:
        return next((n for n in self.nodes if n.id == node_id), None)


class Defect(BaseModel):
    """A problem the mechanical validator caught in a planner-produced DAG."""
    check: str          # which validator found it
    node_id: str | None
    severity: str       # 'fatal' | 'warn'
    message: str

    def __str__(self) -> str:
        where = f"[{self.node_id}] " if self.node_id else ""
        return f"({self.severity}) {self.check}: {where}{self.message}"


class ValidationReport(BaseModel):
    defects: list[Defect]

    @property
    def fatal(self) -> list[Defect]:
        return [d for d in self.defects if d.severity == "fatal"]

    @property
    def ok(self) -> bool:
        return not self.fatal
