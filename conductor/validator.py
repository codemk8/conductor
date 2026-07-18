"""Mechanical validation of a planner-produced TaskDAG.

This is the part a human chatting with a frontier model never does:
deterministic, repo-grounded checks that catch plausible-but-wrong plans
BEFORE any solver spends a token.

Checks (language-agnostic ones here; Python-specific in py_backend.py):
  V1  schema           — pydantic (already enforced at parse time)
  V2  acyclicity       — DAG has no cycles, no dangling depends_on
  V3  path grounding   — target files are inside the repo; existing files
                         referenced actually exist; new files live in
                         plausible dirs
  V4  interface wiring — every `requires` is provided by some dependency
                         (transitively); no two nodes provide the same
                         symbol; provider ordering respects depends_on
  V5  overlap          — two nodes that edit the same file must be
                         dependency-ordered, else integration conflict
  V6  granularity      — est_loc within band; too-big nodes flagged
  V7  test sanity      — every node has >=1 acceptance test targeting its
                         own provides/files; test files don't collide
"""
from __future__ import annotations

import os
from collections import defaultdict
from graphlib import TopologicalSorter, CycleError

from .schemas import TaskDAG, Defect, ValidationReport

MAX_NODE_LOC = 400
MIN_NODE_LOC = 5


def validate_dag(dag: TaskDAG, repo_root: str) -> ValidationReport:
    defects: list[Defect] = []
    ids = {n.id for n in dag.nodes}

    # ---- V2: acyclicity & dangling deps -------------------------------
    graph = {}
    for n in dag.nodes:
        for d in n.depends_on:
            if d not in ids:
                defects.append(Defect(
                    check="V2.dangling", node_id=n.id, severity="fatal",
                    message=f"depends_on unknown node '{d}'"))
        graph[n.id] = {d for d in n.depends_on if d in ids}
    try:
        list(TopologicalSorter(graph).static_order())
    except CycleError as e:
        defects.append(Defect(
            check="V2.cycle", node_id=None, severity="fatal",
            message=f"dependency cycle: {e.args[1]}"))

    # ---- V3: path grounding -------------------------------------------
    # New files in new subdirectories are normal feature work; a hallucinated
    # layout is when the path's ANCHOR (first existing-ancestor walk) fails —
    # e.g. 'src/x.ts' in a repo that has no 'src/'. Flag only those.
    known_dirs = _repo_dirs(repo_root)
    seen_paths: set[tuple[str, str]] = set()
    for n in dag.nodes:
        for f in dict.fromkeys(n.target_files + [t.file for t in n.acceptance_tests]):
            if (n.id, f) in seen_paths:
                continue
            seen_paths.add((n.id, f))
            if os.path.exists(os.path.join(repo_root, f)):
                continue
            anchor = f.split("/")[0]
            if "/" in f and anchor not in known_dirs:
                defects.append(Defect(
                    check="V3.path", node_id=n.id, severity="fatal",
                    message=f"'{f}' anchors in '{anchor}/', which does not "
                            f"exist in the repo — planner hallucinated the layout"))

    # ---- V4: interface wiring -----------------------------------------
    providers: dict[str, str] = {}
    for n in dag.nodes:
        for iface in n.provides:
            if iface.name in providers:
                defects.append(Defect(
                    check="V4.dup_provider", node_id=n.id, severity="fatal",
                    message=f"interface '{iface.name}' also provided by "
                            f"node '{providers[iface.name]}'"))
            providers[iface.name] = n.id

    ancestors = _transitive_deps(graph)
    for n in dag.nodes:
        for req in n.requires:
            if req not in providers:
                defects.append(Defect(
                    check="V4.unprovided", node_id=n.id, severity="fatal",
                    message=f"requires interface '{req}' that no node provides"))
            elif providers[req] != n.id and providers[req] not in ancestors[n.id]:
                defects.append(Defect(
                    check="V4.unordered", node_id=n.id, severity="fatal",
                    message=f"requires '{req}' from node '{providers[req]}' "
                            f"but has no dependency path to it — solver would "
                            f"build against an interface that may not exist yet"))

    # ---- V5: file overlap ----------------------------------------------
    file_owners: dict[str, list[str]] = defaultdict(list)
    for n in dag.nodes:
        for f in n.target_files:
            file_owners[f].append(n.id)
    for f, owners in file_owners.items():
        if len(owners) > 1:
            for a, b in _pairs(owners):
                if a not in ancestors[b] and b not in ancestors[a]:
                    defects.append(Defect(
                        check="V5.overlap", node_id=b, severity="fatal",
                        message=f"nodes '{a}' and '{b}' both edit '{f}' with no "
                                f"dependency ordering — parallel diffs will collide"))

    # ---- V6: granularity -------------------------------------------------
    for n in dag.nodes:
        if n.est_loc > MAX_NODE_LOC:
            defects.append(Defect(
                check="V6.too_big", node_id=n.id, severity="warn",
                message=f"est {n.est_loc} LOC > {MAX_NODE_LOC}; split further"))
        if n.est_loc < MIN_NODE_LOC:
            defects.append(Defect(
                check="V6.trivial", node_id=n.id, severity="warn",
                message=f"est {n.est_loc} LOC — likely not worth a node"))

    # ---- V7: test sanity -------------------------------------------------
    test_files: dict[str, str] = {}
    for n in dag.nodes:
        if not n.acceptance_tests:
            defects.append(Defect(
                check="V7.untested", node_id=n.id, severity="fatal",
                message="node has no acceptance tests — nothing gates payment/merge"))
        for t in n.acceptance_tests:
            if t.file in test_files and test_files[t.file] != n.id:
                defects.append(Defect(
                    check="V7.test_collision", node_id=n.id, severity="fatal",
                    message=f"test file '{t.file}' also written by node "
                            f"'{test_files[t.file]}'"))
            test_files[t.file] = n.id

    return ValidationReport(defects=defects)


# ---------------------------------------------------------------- helpers
def _repo_dirs(root: str) -> set[str]:
    dirs = {"."}
    for base, subdirs, _ in os.walk(root):
        subdirs[:] = [d for d in subdirs if d not in
                      {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        rel = os.path.relpath(base, root)
        if rel != ".":
            dirs.add(rel)
    return dirs


def _transitive_deps(graph: dict[str, set[str]]) -> dict[str, set[str]]:
    memo: dict[str, set[str]] = {}

    def walk(node: str, seen: frozenset[str] = frozenset()) -> set[str]:
        if node in memo:
            return memo[node]
        if node in seen:            # cycle — V2 reports it; avoid recursion here
            return set()
        acc: set[str] = set()
        for d in graph.get(node, ()):  # direct deps
            acc.add(d)
            acc |= walk(d, seen | {node})
        memo[node] = acc
        return acc

    return {n: walk(n) for n in graph}


def _pairs(xs: list[str]):
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            yield xs[i], xs[j]
