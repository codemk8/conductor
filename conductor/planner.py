"""Planner prompt construction + DAG parsing/repair-loop plumbing.

The planner is any frontier model/agent. We hand it a repo digest and the
goal; it must return ONLY a TaskDAG JSON object. Validation failures are
formatted back into a repair prompt.
"""
from __future__ import annotations

import json
import os
import re
import subprocess

from pydantic import ValidationError

from .schemas import TaskDAG, ValidationReport

DAG_SCHEMA_HINT = """
Return ONLY a JSON object with this shape (no prose, no markdown fence):
{
  "goal": str,
  "repo": str,
  "nodes": [
    {
      "id": "kebab-or-snake-id",
      "title": str,
      "spec": "self-contained instructions for a solver agent that will see ONLY this node",
      "target_files": ["repo/relative/paths this node may create or modify"],
      "provides": [{"name": "Symbol.or.function", "file": "where/it/lives.py",
                     "signature": "def full_typed_signature(...) -> T", "description": str}],
      "requires": ["interface names from OTHER nodes' provides"],
      "depends_on": ["node-ids that must land first"],
      "acceptance_tests": [{"file": "tests/test_x.py", "code": "complete runnable pytest file"}],
      "est_loc": int
    }
  ],
  "integration_tests": [{"file": "tests/test_integration_x.py", "code": "..."}]
}

Hard rules:
- Acceptance tests must FAIL via NotImplementedError/AssertionError against
  unimplemented stubs of the declared interfaces, and PASS once the node is
  correctly implemented. They may only import the node's own provides plus
  its declared requires.
- Two nodes may not modify the same file unless dependency-ordered.
- Every `requires` must be provided by a node reachable through depends_on.
- Keep nodes 30-400 estimated LOC. Split anything bigger.
- integration_tests exercise the WHOLE feature end-to-end across nodes.
"""


def build_planner_prompt(goal: str, repo_root: str, extra: str = "") -> str:
    digest = repo_digest(repo_root)
    return (
        f"You are the planning module of a build-orchestration system.\n"
        f"GOAL:\n{goal}\n\n"
        f"REPO DIGEST (structure, key interfaces, test layout):\n{digest}\n\n"
        f"{extra}\n"
        f"Decompose the goal into a dependency-ordered DAG of independently "
        f"implementable, independently testable tasks.\n{DAG_SCHEMA_HINT}"
    )


def build_repair_prompt(dag_json: str, report: ValidationReport) -> str:
    bullets = "\n".join(f"- {d}" for d in report.defects)
    return (
        "Your previous task DAG failed mechanical validation.\n"
        f"DEFECTS:\n{bullets}\n\n"
        "Fix EVERY fatal defect. Return the corrected, complete JSON DAG "
        "(same schema, no prose).\nPREVIOUS DAG:\n" + dag_json
    )


def parse_dag(raw: str) -> TaskDAG | ValidationError:
    txt = raw.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", txt, re.S)
    if m:
        txt = m.group(1)
    start, end = txt.find("{"), txt.rfind("}")
    if start >= 0:
        txt = txt[start:end + 1]
    try:
        return TaskDAG.model_validate(json.loads(txt))
    except (json.JSONDecodeError, ValidationError) as e:  # V1 failures
        return e  # caller turns this into a repair prompt


# ---------------------------------------------------------------- digest
def repo_digest(root: str, max_chars: int = 12000) -> str:
    """Compact, planner-oriented repo summary: tree + public symbols + tests."""
    lines: list[str] = ["### FILE TREE"]
    for base, subdirs, files in os.walk(root):
        subdirs[:] = sorted(d for d in subdirs if d not in
                            {".git", "node_modules", "__pycache__",
                             ".venv", "venv", ".mypy_cache", ".pytest_cache"})
        rel = os.path.relpath(base, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth > 4:
            continue
        indent = "  " * depth
        if rel != ".":
            lines.append(f"{indent}{os.path.basename(base)}/")
        for f in sorted(files):
            if f.endswith((".pyc", ".so", ".lock")):
                continue
            lines.append(f"{indent}  {f}")

    lines.append("\n### PUBLIC PYTHON SYMBOLS (name :: signature)")
    lines.extend(_python_symbols(root))

    git = _git_summary(root)
    if git:
        lines.append("\n### RECENT CHANGE HOTSPOTS (git)")
        lines.append(git)

    out = "\n".join(lines)
    return out[:max_chars] + ("\n…(truncated)" if len(out) > max_chars else "")


def _python_symbols(root: str, cap: int = 250) -> list[str]:
    import ast
    out: list[str] = []
    for base, subdirs, files in os.walk(root):
        subdirs[:] = [d for d in subdirs if d not in
                      {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        for f in files:
            if not f.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(base, f), root)
            try:
                tree = ast.parse(open(os.path.join(base, f)).read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not n.name.startswith("_"):
                        out.append(f"{rel} :: def {n.name}({_args(n)})")
                elif isinstance(n, ast.ClassDef):
                    meths = [m.name for m in n.body
                             if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                             and not m.name.startswith("_")]
                    out.append(f"{rel} :: class {n.name}"
                               f"({', '.join(meths[:8])})")
            if len(out) > cap:
                out.append("…(symbol list truncated)")
                return out
    return out


def _args(fn) -> str:
    return ", ".join(a.arg for a in fn.args.args)


def _git_summary(root: str) -> str:
    try:
        r = subprocess.run(
            ["git", "log", "--pretty=format:", "--name-only", "-n", "50"],
            capture_output=True, text=True, cwd=root, timeout=20)
        if r.returncode != 0:
            return ""
        from collections import Counter
        counts = Counter(l for l in r.stdout.splitlines() if l.strip())
        return "\n".join(f"  {c:>3}x {f}" for f, c in counts.most_common(12))
    except Exception:
        return ""
