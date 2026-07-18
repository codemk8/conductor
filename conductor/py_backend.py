"""Python-specific validation backend.

  V8  stub compile     — write NotImplementedError stubs for every contract
                         into a scratch copy of the repo; they must import.
  V9  cross-node types — mypy over the stubbed repo: producer/consumer
                         signatures must agree BEFORE any implementation.
  V10 test-fails-right — each acceptance test, run against the stubbed
                         repo, must FAIL (not error at collection, not
                         pass) and must fail via NotImplementedError or an
                         assertion that touches the node's own symbols.
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import tempfile

from .schemas import TaskDAG, TaskNode, Defect

PYTEST_TIMEOUT = 120


def make_stub_workspace(dag: TaskDAG, repo_root: str) -> str:
    """Copy the repo and inject contract stubs + acceptance tests."""
    ws = tempfile.mkdtemp(prefix="conductor_stub_")
    shutil.copytree(repo_root, ws, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(
                        ".git", "node_modules", "__pycache__", ".venv", "venv"))
    for n in dag.nodes:
        _inject_stubs(ws, n)
        for t in n.acceptance_tests:
            path = os.path.join(ws, t.file)
            os.makedirs(os.path.dirname(path) or ws, exist_ok=True)
            with open(path, "w") as f:
                f.write(t.code)
    return ws


def _inject_stubs(ws: str, node: TaskNode) -> None:
    """Append stub defs for provided interfaces that don't exist yet."""
    by_file: dict[str, list] = {}
    for iface in node.provides:
        by_file.setdefault(iface.file, []).append(iface)
    for file, ifaces in by_file.items():
        path = os.path.join(ws, file)
        os.makedirs(os.path.dirname(path) or ws, exist_ok=True)
        existing = ""
        if os.path.exists(path):
            with open(path) as f:
                existing = f.read()
        stubs = []
        for i in ifaces:
            if _symbol_exists(existing, i.name):
                continue
            stubs.append(_stub_source(i))
        if stubs:
            with open(path, "a") as f:
                f.write("\n\n# --- conductor contract stubs ---\n")
                f.write("\n\n".join(stubs) + "\n")


def _symbol_exists(src: str, name: str) -> bool:
    root = name.split(".")[0]
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False
    return any(getattr(n, "name", None) == root
               for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))


def _stub_source(iface) -> str:
    sig = iface.signature.strip()
    if "." in iface.name:                     # method on a class
        cls, _meth = iface.name.split(".", 1)
        body = f"    {sig}:\n        raise NotImplementedError('{iface.name}')"
        return f"class {cls}:\n{body}"
    if sig.startswith("def ") or sig.startswith("async def "):
        return f"{sig}:\n    raise NotImplementedError('{iface.name}')"
    return f"{iface.name} = None  # {sig}"


# ------------------------------------------------------------------ checks
def check_stub_compile(ws: str, dag: TaskDAG) -> list[Defect]:
    defects = []
    for n in dag.nodes:
        for f in {i.file for i in n.provides}:
            r = subprocess.run(
                ["python3", "-m", "py_compile", os.path.join(ws, f)],
                capture_output=True, text=True)
            if r.returncode != 0:
                defects.append(Defect(
                    check="V8.stub_compile", node_id=n.id, severity="fatal",
                    message=f"contract stubs for '{f}' don't compile — "
                            f"planner emitted invalid signatures: "
                            f"{r.stderr.strip().splitlines()[-1] if r.stderr else '?'}"))
    return defects


def check_types(ws: str) -> list[Defect]:
    r = subprocess.run(
        ["python3", "-m", "mypy", "--ignore-missing-imports",
         "--no-error-summary", "--follow-imports=silent", "."],
        capture_output=True, text=True, cwd=ws, timeout=300)
    defects = []
    for line in r.stdout.splitlines():
        m = re.match(r"(.+?):(\d+): error: (.+)", line)
        if m and "conductor contract stubs" not in m.group(3):
            defects.append(Defect(
                check="V9.types", node_id=None, severity="warn",
                message=f"{m.group(1)}:{m.group(2)} {m.group(3)}"))
    return defects


def check_tests_fail_right(ws: str, dag: TaskDAG) -> list[Defect]:
    """Every acceptance test must fail against stubs, for the right reason."""
    defects = []
    for n in dag.nodes:
        for t in n.acceptance_tests:
            r = subprocess.run(
                ["python3", "-m", "pytest", t.file, "-x", "-q",
                 "--no-header", "-p", "no:cacheprovider"],
                capture_output=True, text=True, cwd=ws, timeout=PYTEST_TIMEOUT)
            out = r.stdout + r.stderr
            if r.returncode == 0:
                defects.append(Defect(
                    check="V10.vacuous", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' PASSES against empty stubs — it gates "
                            f"nothing; a solver could get paid for a no-op"))
            elif _is_collection_error(out):
                defects.append(Defect(
                    check="V10.broken_test", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' doesn't even collect/import — the test "
                            f"itself is broken: {_first_error(out)}"))
            elif "NotImplementedError" not in out and "AssertionError" not in out:
                defects.append(Defect(
                    check="V10.wrong_reason", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' fails for the wrong reason "
                            f"({_first_error(out)}) — not by exercising the "
                            f"node's contract"))
    return defects


def _is_collection_error(out: str) -> bool:
    return ("errors during collection" in out or "ERRORS" in out
            or "ImportError while importing" in out or "collected 0 items" in out)


def _first_error(out: str) -> str:
    for line in out.splitlines():
        if line.startswith("E ") or "Error" in line:
            return line.strip()[:160]
    return out.strip().splitlines()[-1][:160] if out.strip() else "?"
