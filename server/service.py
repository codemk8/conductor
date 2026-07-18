"""Domain logic for the Conductor UI API.

Every mutating function here: loads the run, mutates it, appends an Event,
bumps updated_at, saves, and returns the fresh RunRecord. Solver claims are
NEVER trusted — record_node_result stores whatever the CALLER reports as
server-side verification; nothing here marks a node landed on its own say-so.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from graphlib import CycleError
from typing import Any, Optional

from conductor.schemas import TaskDAG
from conductor.validator import validate_dag
from conductor.orchestrator import dispatch_waves, build_solver_prompt
from conductor.planner import parse_dag

from server import store
from server.models import (
    Attribution,
    Event,
    LedgerDefect,
    NodeState,
    NodeStatus,
    NodeResult,
    Review,
    RunRecord,
    RunStatus,
    RunSummary,
    ValidationBlock,
)

# statuses at/after which the plan is locked: no more dag replacement or
# per-node review (API.md: "409 once plan is approved or later")
_LOCKED_STATUSES = (
    RunStatus.approved,
    RunStatus.dispatching,
    RunStatus.integrating,
    RunStatus.landed,
    RunStatus.failed,
)
_REVIEWABLE_STATUSES = (RunStatus.awaiting_review, RunStatus.changes_requested)


class ApiError(Exception):
    """Carries a status code + FastAPI-style detail (str or dict)."""

    def __init__(self, status_code: int, detail: Any):
        self.status_code = status_code
        self.detail = detail
        super().__init__(str(detail))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _event(run: RunRecord, type_: str, message: str, node_id: Optional[str] = None) -> None:
    now = _now()
    run.events.append(Event(ts=now, type=type_, message=message, node_id=node_id))
    run.updated_at = now


def _load_or_404(run_id: str) -> RunRecord:
    run = store.load(run_id)
    if run is None:
        raise ApiError(404, f"run '{run_id}' not found")
    return run


def _save(run: RunRecord) -> RunRecord:
    store.save(run)
    return run


# ------------------------------------------------------------- summaries
def to_summary(run: RunRecord) -> RunSummary:
    node_count = len(run.dag.nodes) if run.dag else 0
    approved_nodes = sum(
        1 for ns in run.node_states.values()
        if ns.review is not None and ns.review.decision == "approved"
    )
    fatal = sum(1 for d in run.defects if d.severity == "fatal")
    warn = sum(1 for d in run.defects if d.severity == "warn")
    planner = sum(1 for d in run.defects if d.attribution == Attribution.planner)
    harness = sum(1 for d in run.defects if d.attribution == Attribution.harness)
    return RunSummary(
        id=run.id, goal=run.goal, repo=run.repo, status=run.status,
        created_at=run.created_at, updated_at=run.updated_at,
        node_count=node_count, approved_nodes=approved_nodes,
        defect_counts={"fatal": fatal, "warn": warn},
        attribution_counts={"planner": planner, "harness": harness},
    )


# ------------------------------------------------------------- dag attach
def _attach_dag_internal(run: RunRecord, dag_input: Any) -> None:
    raw = dag_input if isinstance(dag_input, str) else json.dumps(dag_input)
    parsed = parse_dag(raw)
    if not isinstance(parsed, TaskDAG):
        run.dag = None
        run.node_states = {}
        run.validation = None
        run.waves = None
        run.status = RunStatus.plan_invalid
        run.defects.append(LedgerDefect(
            check="V1.schema", node_id=None, severity="fatal",
            message=str(parsed)[:500], attribution=Attribution.planner, round=0))
        _event(run, "plan_invalid", f"dag failed schema validation: {str(parsed)[:300]}")
        return

    run.dag = parsed
    run.node_states = {n.id: NodeState(status=NodeStatus.planned) for n in parsed.nodes}
    run.validation = None
    run.waves = None
    run.plan_review = None
    run.status = RunStatus.awaiting_review
    _event(run, "dag_attached", f"dag attached with {len(parsed.nodes)} node(s)")


def attach_dag(run_id: str, dag_input: Any) -> RunRecord:
    run = _load_or_404(run_id)
    if run.status in _LOCKED_STATUSES:
        raise ApiError(409, f"cannot replace dag: run status is "
                            f"'{run.status.value}' (approved or later)")
    _attach_dag_internal(run, dag_input)
    return _save(run)


# ------------------------------------------------------------- validate
def _validate_internal(run: RunRecord) -> None:
    assert run.dag is not None
    repo_exists = os.path.isdir(run.repo)
    round_num = sum(1 for e in run.events if e.type == "validate") + 1

    if repo_exists:
        report = validate_dag(run.dag, run.repo)
        defects = list(report.defects)
    else:
        defects = []
        _event(run, "validate_skipped",
               f"repo path '{run.repo}' does not exist on this machine; "
               f"structural repo-grounded checks skipped (seeded demo runs "
               f"reference the experiment machine's repo)")

    run.validation = ValidationBlock(defects=defects)
    for d in defects:
        run.defects.append(LedgerDefect(
            **d.model_dump(), attribution=Attribution.planner, round=round_num))

    # orchestrator.dispatch_waves() raises graphlib.CycleError on a cyclic
    # DAG (V2.cycle is a fatal defect that already blocks the approve gate;
    # we just must not let it crash this request). A dangling depends_on
    # (V2.dangling, also fatal) can make dispatch_waves emit a ghost wave
    # entry with no matching TaskNode — drop those defensively too.
    try:
        waves = dispatch_waves(run.dag)
        run.waves = [[n.id for n in wave if n is not None] for wave in waves]
    except CycleError:
        run.waves = None

    for n in run.dag.nodes:
        ns = run.node_states.get(n.id)
        if ns is not None and ns.status == NodeStatus.planned:
            ns.status = NodeStatus.validated

    _event(run, "validate",
           f"validation pass complete: {len(defects)} defect(s) found "
           f"({'repo-grounded checks ran' if repo_exists else 'repo-grounded checks skipped'})")


def validate_run(run_id: str) -> RunRecord:
    run = _load_or_404(run_id)
    if run.dag is None:
        raise ApiError(409, "no dag attached; nothing to validate")
    _validate_internal(run)
    return _save(run)


# ------------------------------------------------------------- create
def create_run(
    goal: str,
    repo: str,
    dag: Any = None,
    recorded_defects: Optional[list] = None,
    validate: bool = True,
    run_id: Optional[str] = None,
) -> RunRecord:
    rid = run_id or store.new_run_id()
    now = _now()
    run = RunRecord(
        id=rid, goal=goal, repo=repo, status=RunStatus.awaiting_plan,
        created_at=now, updated_at=now, dag=None, validation=None, waves=None,
        node_states={}, defects=[], plan_review=None, integration=None, events=[],
    )
    _event(run, "created", f"run created for goal: {goal[:160]}")

    if recorded_defects:
        conv = [d if isinstance(d, LedgerDefect) else LedgerDefect.model_validate(d)
                for d in recorded_defects]
        run.defects.extend(conv)
        _event(run, "recorded_defects", f"seeded {len(conv)} recorded ledger defect(s)")

    if dag is not None:
        _attach_dag_internal(run, dag)
        if run.status != RunStatus.plan_invalid and validate:
            _validate_internal(run)

    return _save(run)


# ------------------------------------------------------------- node review
def review_node(run_id: str, node_id: str, decision: str, note: str = "") -> RunRecord:
    run = _load_or_404(run_id)
    if run.status in _LOCKED_STATUSES:
        raise ApiError(409, f"plan already approved (status='{run.status.value}'); "
                            f"node reviews are locked")
    if node_id not in run.node_states:
        raise ApiError(404, f"node '{node_id}' not found in run '{run_id}'")
    run.node_states[node_id].review = Review(decision=decision, note=note, at=_now())
    _event(run, "review", f"node '{node_id}' reviewed: {decision}"
                          + (f" — {note}" if note else ""), node_id=node_id)
    return _save(run)


# ------------------------------------------------------------- the gate
def approve_plan(run_id: str, note: str = "") -> RunRecord:
    run = _load_or_404(run_id)
    reasons: list[str] = []

    if run.dag is None:
        reasons.append("no DAG attached to this run")
    else:
        if run.validation is None:
            reasons.append("validation has not been run yet")
        else:
            fatal = [d for d in run.validation.defects if d.severity == "fatal"]
            if fatal:
                detail = "; ".join(f"{d.check} [{d.node_id or '-'}]" for d in fatal)
                reasons.append(f"validation has {len(fatal)} fatal defect(s): {detail}")

        unreviewed = [n.id for n in run.dag.nodes
                      if run.node_states.get(n.id) is None
                      or run.node_states[n.id].review is None]
        if unreviewed:
            reasons.append("node(s) not yet reviewed: " + ", ".join(unreviewed))

        changes_wanted = [n.id for n in run.dag.nodes
                          if run.node_states.get(n.id) is not None
                          and run.node_states[n.id].review is not None
                          and run.node_states[n.id].review.decision == "changes_requested"]
        if changes_wanted:
            reasons.append("node(s) have requested changes: " + ", ".join(changes_wanted))

    if run.status not in _REVIEWABLE_STATUSES:
        reasons.append(f"run status is '{run.status.value}', not awaiting review")

    if reasons:
        raise ApiError(409, {"reasons": reasons})

    run.plan_review = Review(decision="approved", note=note, at=_now())
    run.status = RunStatus.approved
    first_wave = run.waves[0] if run.waves else []
    for nid in first_wave:
        run.node_states[nid].status = NodeStatus.ready
    _event(run, "approve", "plan approved" + (f": {note}" if note else ""))
    return _save(run)


def request_changes(run_id: str, note: str = "") -> RunRecord:
    run = _load_or_404(run_id)
    if run.dag is None:
        raise ApiError(409, "no dag attached to this run")
    if run.status not in _REVIEWABLE_STATUSES:
        raise ApiError(409, f"cannot request changes: run status is '{run.status.value}'")
    run.plan_review = Review(decision="changes_requested", note=note, at=_now())
    run.status = RunStatus.changes_requested
    _event(run, "request_changes", "changes requested" + (f": {note}" if note else ""))
    return _save(run)


# ------------------------------------------------------------- dispatch
def dispatch(run_id: str) -> tuple[RunRecord, dict[str, str]]:
    run = _load_or_404(run_id)
    if run.status not in (RunStatus.approved, RunStatus.dispatching):
        raise ApiError(409, f"cannot dispatch while status is '{run.status.value}'")
    if run.dag is None or run.waves is None:
        raise ApiError(409, "no dag/waves computed for this run")

    ready_ids = [n.id for n in run.dag.nodes
                 if run.node_states[n.id].status == NodeStatus.ready]
    prompts: dict[str, str] = {}
    for nid in ready_ids:
        node = run.dag.node(nid)
        run.node_states[nid].status = NodeStatus.dispatched
        prompts[nid] = build_solver_prompt(run.dag, node, workdir=run.repo)
        _event(run, "dispatch", f"dispatched node '{nid}'", node_id=nid)

    run.status = RunStatus.dispatching
    _save(run)
    return run, prompts


# ------------------------------------------------------------- results
def record_node_result(run_id: str, node_id: str, passed: bool, tail: str = "") -> RunRecord:
    run = _load_or_404(run_id)
    if run.dag is None or node_id not in run.node_states:
        raise ApiError(404, f"node '{node_id}' not found in run '{run_id}'")

    run.node_states[node_id].result = NodeResult(passed=passed, tail=tail, at=_now())
    run.node_states[node_id].status = NodeStatus.landed if passed else NodeStatus.failed
    _event(run, "node_result",
           f"node '{node_id}' {'landed' if passed else 'failed'} "
           f"(server-side verification)", node_id=node_id)

    if not passed:
        run.status = RunStatus.failed
        _event(run, "run_failed", f"run failed: node '{node_id}' did not pass "
                                  f"server-side verification")
    else:
        wave = next((w for w in (run.waves or []) if node_id in w), None)
        if wave is not None and all(
            run.node_states[i].status == NodeStatus.landed for i in wave
        ):
            idx = run.waves.index(wave)
            if idx + 1 < len(run.waves):
                next_wave = run.waves[idx + 1]
                for nid2 in next_wave:
                    run.node_states[nid2].status = NodeStatus.ready
                _event(run, "wave_ready",
                       f"wave {idx + 2} ready ({len(next_wave)} node(s))")
            else:
                run.status = RunStatus.integrating
                _event(run, "integrating", "all waves landed; ready for integration")

    return _save(run)


def record_integration(run_id: str, passed: bool, tail: str = "") -> RunRecord:
    run = _load_or_404(run_id)
    if run.status != RunStatus.integrating:
        raise ApiError(409, f"cannot record integration while status is "
                            f"'{run.status.value}'")
    run.integration = NodeResult(passed=passed, tail=tail, at=_now())
    run.status = RunStatus.landed if passed else RunStatus.failed
    _event(run, "integration", f"integration {'passed' if passed else 'failed'}")
    return _save(run)


# ------------------------------------------------------------- attribution
def set_attribution(run_id: str, index: int, attribution: Attribution) -> RunRecord:
    run = _load_or_404(run_id)
    if index < 0 or index >= len(run.defects):
        raise ApiError(404, f"defect index {index} out of range for run '{run_id}'")
    attr = attribution if isinstance(attribution, Attribution) else Attribution(attribution)
    run.defects[index].attribution = attr
    _event(run, "attribution", f"defect #{index} attribution set to '{attr.value}'")
    return _save(run)
