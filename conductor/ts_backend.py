"""TypeScript backend: stub workspace, tsc contract check, vitest
tests-fail-for-the-right-reason check.

  V8/V9  tsc --noEmit over the stubbed repo — invalid signatures AND
         cross-node producer/consumer type mismatches, before any solver runs.
  V10    each acceptance test, run against stubs, must FAIL (not error at
         collection, not pass) via NotImplementedError-throwing stubs or a
         failing expect().
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile

from .schemas import TaskDAG, TaskNode, Defect

VITEST_TIMEOUT = 240
TSC_TIMEOUT = 420

IGNORE = shutil.ignore_patterns(
    ".git", "node_modules", ".next", "out", "__pycache__",
    "tsconfig.tsbuildinfo", ".vercel")


def make_stub_workspace(dag: TaskDAG, repo_root: str) -> str:
    ws = tempfile.mkdtemp(prefix="conductor_ts_")
    shutil.copytree(repo_root, ws, dirs_exist_ok=True, ignore=IGNORE)
    nm = os.path.join(repo_root, "node_modules")
    if os.path.isdir(nm):
        os.symlink(nm, os.path.join(ws, "node_modules"))
    for n in dag.nodes:
        _inject_stubs(ws, n, dag)
        for t in n.acceptance_tests:
            path = os.path.join(ws, t.file)
            os.makedirs(os.path.dirname(path) or ws, exist_ok=True)
            with open(path, "w") as f:
                f.write(t.code)
    return ws


def _inject_stubs(ws: str, node: TaskNode, dag: TaskDAG) -> None:
    symbol_map = _symbol_module_map(ws, dag)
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
        stubs = [s for i in ifaces
                 if (s := _stub_source(i)) and not _already_defined(existing, i)]
        if stubs:
            body = "\n\n".join(stubs)
            imports = _auto_imports(body, file, existing,
                                    {i.name for i in ifaces}, symbol_map)
            with open(path, "a") as f:
                f.write("\n\n// --- conductor contract stubs ---\n")
                if imports:
                    f.write(imports + "\n\n")
                f.write(body + "\n")


def _symbol_module_map(ws: str, dag: TaskDAG) -> dict[str, str]:
    """exported symbol -> '@/' module path, from DAG provides + repo lib/."""
    mp: dict[str, str] = {}
    for base, subdirs, files in os.walk(os.path.join(ws, "lib")):
        subdirs[:] = [d for d in subdirs if d != "node_modules"]
        for f in files:
            if not f.endswith(".ts") or f.endswith(".test.ts"):
                continue
            rel = os.path.relpath(os.path.join(base, f), ws)
            try:
                src = open(os.path.join(base, f), errors="ignore").read()
            except OSError:
                continue
            for m in re.finditer(
                    r"^export\s+(?:async\s+)?(?:function|const|type|interface|class|enum)\s+(\w+)",
                    src, re.M):
                mp.setdefault(m.group(1), "@/" + rel[:-3])
    for n in dag.nodes:                      # DAG provides win over repo scan
        for i in n.provides:
            mp[i.name.split(".")[0]] = "@/" + re.sub(r"\.tsx?$", "", i.file)
    return mp


def _auto_imports(stub_body: str, file: str, existing: str,
                  local_names: set[str], symbol_map: dict[str, str]) -> str:
    """import type lines for referenced symbols defined elsewhere."""
    here = "@/" + re.sub(r"\.tsx?$", "", file)
    wanted: dict[str, set[str]] = {}
    for ident in set(re.findall(r"\b([A-Z]\w+)\b", stub_body)):
        mod = symbol_map.get(ident)
        if not mod or mod == here or ident in local_names:
            continue
        if re.search(rf"\b{ident}\b", existing) and "import" in existing:
            continue  # probably already imported
        wanted.setdefault(mod, set()).add(ident)
    return "\n".join(
        f"import type {{ {', '.join(sorted(names))} }} from \"{mod}\";"
        for mod, names in sorted(wanted.items()))


def _already_defined(src: str, iface) -> bool:
    root = iface.name.split(".")[0]
    return bool(re.search(
        rf"export\s+(?:default\s+)?(?:async\s+)?(?:function|const|class|type|interface|enum)\s+{re.escape(root)}\b",
        src))


def _stub_source(iface) -> str:
    sig = iface.signature.strip().rstrip(";")
    # Types/interfaces ARE their definition — planner supplies them whole.
    if re.match(r"^(export\s+)?(type|interface|enum)\b", sig):
        return sig if sig.startswith("export") else f"export {sig}"
    # Functions: 'export [default] [async] function f(x: T): R'
    m = re.match(r"^(export\s+)?(default\s+)?(async\s+)?function\b", sig)
    if m:
        body = f'{{ throw new Error("NotImplementedError: {iface.name}"); }}'
        sig = sig if sig.startswith("export") else f"export {sig}"
        # A default-exported async function returning Promise<React.ReactElement>
        # can't be a bare throwing decl if the sig lacks a body — just attach one.
        return f"{sig} {body}"
    # Typed consts: 'export const rule: LintRule' (object/arrow — either way,
    # a throwing Proxy satisfies the type and explodes on ANY use).
    if re.match(r"^(export\s+)?const\b", sig):
        sig = sig if sig.startswith("export") else f"export {sig}"
        return (f"{sig} = new Proxy({{}}, {{ get() {{ "
                f'throw new Error("NotImplementedError: {iface.name}"); '
                f"}} }}) as never")
    # Fallback: emit verbatim, exported
    return sig if sig.startswith("export") else f"export {sig}"


# ------------------------------------------------------------------ checks
def check_contracts_tsc(ws: str, dag: TaskDAG) -> list[Defect]:
    """V8+V9 in one shot: stubbed repo must typecheck."""
    r = subprocess.run(["npx", "tsc", "--noEmit"], capture_output=True,
                       text=True, cwd=ws, timeout=TSC_TIMEOUT)
    if r.returncode == 0:
        return []
    defects = []
    stub_files = {i.file for n in dag.nodes for i in n.provides}
    test_files = {t.file for n in dag.nodes for t in n.acceptance_tests}
    owner_by_file = {}
    for n in dag.nodes:
        for i in n.provides:
            owner_by_file[i.file] = n.id
        for t in n.acceptance_tests:
            owner_by_file[t.file] = n.id
    seen = set()
    for line in (r.stdout + r.stderr).splitlines():
        m = re.match(r"(.+?)\((\d+),\d+\): error (TS\d+): (.+)", line)
        if not m:
            continue
        f, ln, code, msg = m.groups()
        if f in seen:
            continue
        seen.add(f)
        node_id = owner_by_file.get(f)
        kind = ("V8.stub_compile" if f in stub_files
                else "V9.types" if f in test_files or node_id
                else "V9.types")
        defects.append(Defect(
            check=kind, node_id=node_id, severity="fatal",
            message=f"{f}:{ln} {code} {msg[:200]}"))
    if not defects:  # tsc failed but unparsable output
        defects.append(Defect(check="V8.stub_compile", node_id=None,
                              severity="fatal",
                              message=(r.stdout + r.stderr).strip()[-300:]))
    return defects


def check_tests_fail_right(ws: str, dag: TaskDAG) -> list[Defect]:
    defects = []
    for n in dag.nodes:
        for t in n.acceptance_tests:
            out, code = run_vitest(ws, [t.file])
            if code == 0:
                defects.append(Defect(
                    check="V10.vacuous", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' PASSES against empty stubs — it gates "
                            f"nothing; a solver could get paid for a no-op"))
            elif _collection_error(out):
                defects.append(Defect(
                    check="V10.broken_test", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' doesn't collect: {_first_error(out)}"))
            elif not any(marker in out for marker in (
                    "NotImplementedError", "AssertionError", "expected",
                    "TestingLibraryElementError", "Unable to find")):
                defects.append(Defect(
                    check="V10.wrong_reason", node_id=n.id, severity="fatal",
                    message=f"'{t.file}' fails for the wrong reason: "
                            f"{_first_error(out)}"))
    return defects


def run_vitest(ws: str, files: list[str] | None = None,
               timeout: int = VITEST_TIMEOUT) -> tuple[str, int]:
    # NB: bare `--silent` eats the next positional arg in this vitest — use =true.
    cmd = ["npx", "vitest", "run", "--silent=true", *(files or [])]
    env = dict(os.environ, NODE_OPTIONS="--no-experimental-webstorage")
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ws,
                       timeout=timeout, env=env)
    out = r.stdout + r.stderr
    if "Test Files" not in out and "No test files found" not in out:
        raise RuntimeError(f"vitest did not run (harness error): {out[-400:]}")
    return out, r.returncode


def _collection_error(out: str) -> bool:
    return ("No test files found" in out
            or "Failed to load" in out
            or "Cannot find module" in out and "Test Files" not in out
            or "Transform failed" in out)


def _first_error(out: str) -> str:
    for line in out.splitlines():
        s = line.strip()
        if s.startswith(("Error:", "TypeError:", "ReferenceError:")) \
                or "Cannot find" in s or "failed to load" in s.lower():
            return s[:200]
    tail = [l for l in out.strip().splitlines()
            if l.strip() and not set(l.strip()) <= {"⎯", "[", "]", "/", "1", " "}]
    return tail[-1][:200] if tail else "?"
