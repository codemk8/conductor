"""End-to-end run: validate -> (repair) -> stub-check -> dispatch -> integrate.

Model calls are injected as callables so the harness stays model-agnostic:
the session's Agent tool, an API, or a human can play planner/solver.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from graphlib import TopologicalSorter

from .schemas import TaskDAG, TaskNode, Defect, ValidationReport, NodeStatus
from .validator import validate_dag
from . import py_backend
from .planner import build_repair_prompt, parse_dag

PYTEST_TIMEOUT = 300


@dataclass
class RunLedger:
    """Everything the experiment report needs."""
    planner_rounds: int = 0
    defects_by_round: list[list[Defect]] = field(default_factory=list)
    stub_defects: list[Defect] = field(default_factory=list)
    solver_results: dict[str, dict] = field(default_factory=dict)
    integration: dict = field(default_factory=dict)

    def dump(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump({
                "planner_rounds": self.planner_rounds,
                "defects_by_round": [[d.model_dump() for d in r]
                                     for r in self.defects_by_round],
                "stub_defects": [d.model_dump() for d in self.stub_defects],
                "solver_results": self.solver_results,
                "integration": self.integration,
            }, f, indent=2)


def plan_and_validate(raw_dag_json: str, repo_root: str, replan,
                      max_rounds: int = 4) -> tuple[TaskDAG, RunLedger]:
    """replan(prompt) -> str: called when validation fails."""
    ledger = RunLedger()
    raw = raw_dag_json
    dag = None
    for _ in range(max_rounds):
        ledger.planner_rounds += 1
        parsed = parse_dag(raw)
        if not isinstance(parsed, TaskDAG):
            ledger.defects_by_round.append([Defect(
                check="V1.schema", node_id=None, severity="fatal",
                message=str(parsed)[:500])])
            raw = replan("Your output was not valid DAG JSON:\n"
                         f"{str(parsed)[:800]}\nReturn corrected JSON only.\n"
                         f"PREVIOUS OUTPUT:\n{raw[:6000]}")
            continue
        dag = parsed
        report = validate_dag(dag, repo_root)
        # language-specific checks only when structurally sound
        if report.ok:
            ws = py_backend.make_stub_workspace(dag, repo_root)
            stub_defects = (py_backend.check_stub_compile(ws, dag)
                            + py_backend.check_tests_fail_right(ws, dag))
            ledger.stub_defects.extend(stub_defects)
            report = ValidationReport(defects=report.defects + stub_defects)
        ledger.defects_by_round.append(report.defects)
        if report.ok:
            return dag, ledger
        raw = replan(build_repair_prompt(
            dag.model_dump_json(indent=1), report))
    raise RuntimeError(f"DAG still invalid after {max_rounds} rounds "
                       f"({len(ledger.defects_by_round[-1])} defects)")


# ------------------------------------------------------------- dispatch
def dispatch_waves(dag: TaskDAG) -> list[list[TaskNode]]:
    """Group nodes into parallel waves respecting depends_on."""
    graph = {n.id: set(n.depends_on) for n in dag.nodes}
    ts = TopologicalSorter(graph)
    ts.prepare()
    waves = []
    while ts.is_active():
        ready = list(ts.get_ready())
        waves.append([dag.node(i) for i in ready])
        ts.done(*ready)
    return waves


def build_solver_prompt(dag: TaskDAG, node: TaskNode, workdir: str) -> str:
    reqs = ""
    if node.requires:
        provided = {i.name: i for n in dag.nodes for i in n.provides}
        reqs = "\nINTERFACES YOU MAY USE (already implemented):\n" + "\n".join(
            f"- {provided[r].file} :: {provided[r].signature}"
            for r in node.requires if r in provided)
    tests = "\n".join(f"- {t.file}" for t in node.acceptance_tests)
    return (
        f"You are a solver agent. Work ONLY inside {workdir}.\n"
        f"TASK: {node.title}\n\nSPEC:\n{node.spec}\n"
        f"{reqs}\n"
        f"FILES YOU MAY CREATE/MODIFY (only these):\n"
        + "\n".join(f"- {f}" for f in node.target_files) +
        f"\n\nACCEPTANCE TESTS (already present; do NOT modify them):\n{tests}\n"
        f"Definition of done: `python3 -m pytest {' '.join(t.file for t in node.acceptance_tests)}`"
        f" passes in {workdir}. Implement the interfaces exactly as specified:\n"
        + "\n".join(f"- {i.file} :: {i.signature}" for i in node.provides) +
        "\nRun the tests yourself before finishing. Return a one-line summary "
        "plus the list of files you changed."
    )


def run_node_tests(workdir: str, node: TaskNode) -> dict:
    files = [t.file for t in node.acceptance_tests]
    r = subprocess.run(["python3", "-m", "pytest", *files, "-q", "--no-header",
                        "-p", "no:cacheprovider"],
                       capture_output=True, text=True, cwd=workdir,
                       timeout=PYTEST_TIMEOUT)
    return {"passed": r.returncode == 0,
            "tail": (r.stdout + r.stderr).strip()[-500:]}


def run_integration(workdir: str, dag: TaskDAG) -> dict:
    # write integration tests, then run the ENTIRE suite (repo's + ours)
    for t in dag.integration_tests:
        path = os.path.join(workdir, t.file)
        os.makedirs(os.path.dirname(path) or workdir, exist_ok=True)
        with open(path, "w") as f:
            f.write(t.code)
    r = subprocess.run(["python3", "-m", "pytest", "-q", "--no-header",
                        "-p", "no:cacheprovider"],
                       capture_output=True, text=True, cwd=workdir,
                       timeout=PYTEST_TIMEOUT * 2)
    return {"passed": r.returncode == 0,
            "tail": (r.stdout + r.stderr).strip()[-1500:]}
