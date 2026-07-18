"""Seed the two demo runs described in server/API.md.

Idempotent: re-running replaces run_demo0001 / run_demo0002 in place (fixed
ids). Exercises the same service functions the HTTP API uses, so the state
machine is proven end to end rather than hand-assembled.

Run with: python3.13 -m server.seed   (cwd = repo root)
"""
from __future__ import annotations

import json
import os

from server import service, store

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RUNS_DIR = os.path.join(_REPO_ROOT, "runs")

DEMO1_ID = "run_demo0001"
DEMO2_ID = "run_demo0002"


def _load_json(name: str):
    with open(os.path.join(_RUNS_DIR, name)) as f:
        return json.load(f)


def _with_attribution(raw_defects: list[dict], round_num: int) -> list[dict]:
    return [
        {**d, "attribution": "planner", "round": round_num}
        for d in raw_defects
    ]


def _prefix_replayed_events(run_id: str, prefix: str = "[demo replay] ") -> None:
    """Post-process: label every event on this run as a replay, per API.md
    ("Every replayed event's message is prefixed [demo replay]")."""
    run = store.load(run_id)
    assert run is not None
    for ev in run.events:
        if not ev.message.startswith(prefix):
            ev.message = prefix + ev.message
    store.save(run)


def seed_demo1() -> None:
    """Experiment 1 — Spark linter: the live plan-review demo.
    awaiting_review, no reviews yet, ledger = the 10 recorded round-1 defects.
    """
    dag = _load_json("dag_round1.json")
    recorded = _with_attribution(_load_json("stub_tsc_defects.json"), round_num=1)

    run = service.create_run(
        goal=dag["goal"],
        repo=dag["repo"],
        dag=dag,
        recorded_defects=recorded,
        validate=True,
        run_id=DEMO1_ID,
    )
    assert run.status.value == "awaiting_review", run.status
    print(f"seeded {DEMO1_ID}: status={run.status.value}, "
          f"nodes={len(run.dag.nodes)}, ledger={len(run.defects)}")


def seed_demo2() -> None:
    """Experiment 2 — resume/continue: a clearly-labelled demo replay.
    All nodes reviewed-approved, plan approved, waves dispatched and landed,
    integration passed, status landed.
    """
    dag = _load_json("dag_exp2.json")
    recorded = _with_attribution(_load_json("exp2_stub_defects.json"), round_num=1)

    run = service.create_run(
        goal=dag["goal"],
        repo=dag["repo"],
        dag=dag,
        recorded_defects=recorded,
        validate=True,
        run_id=DEMO2_ID,
    )

    for node in dag["nodes"]:
        run = service.review_node(
            DEMO2_ID, node["id"], "approved",
            note="reviewed during experiment 2 (replay)")

    run = service.approve_plan(DEMO2_ID, note="approved during experiment 2 (replay)")

    # dispatch + land wave by wave until integration is reached
    while True:
        run, prompts = service.dispatch(DEMO2_ID)
        for node_id in prompts:
            run = service.record_node_result(
                DEMO2_ID, node_id, passed=True,
                tail="pytest -q\n1 passed")
        if run.status.value == "integrating":
            break

    run = service.record_integration(
        DEMO2_ID, passed=True, tail="pytest -q\nall suites passed")
    assert run.status.value == "landed", run.status

    _prefix_replayed_events(DEMO2_ID)

    run = store.load(DEMO2_ID)
    print(f"seeded {DEMO2_ID}: status={run.status.value}, "
          f"nodes={len(run.dag.nodes)}, ledger={len(run.defects)}")


def main() -> None:
    seed_demo1()
    seed_demo2()


if __name__ == "__main__":
    main()
