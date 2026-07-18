"""Self-test: build a tiny synthetic repo + a deliberately flawed DAG and
confirm every mechanical check fires. Run: python3 selftest.py"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
from conductor.schemas import TaskDAG  # noqa: E402
from conductor.validator import validate_dag  # noqa: E402
from conductor import py_backend  # noqa: E402

# ---- synthetic repo ------------------------------------------------------
repo = tempfile.mkdtemp(prefix="fake_repo_")
os.makedirs(f"{repo}/app", exist_ok=True)
os.makedirs(f"{repo}/tests", exist_ok=True)
open(f"{repo}/app/__init__.py", "w").write("")
open(f"{repo}/app/store.py", "w").write(
    "class Store:\n    def get(self, k): return self._d.get(k)\n")
open(f"{repo}/tests/test_store.py", "w").write("def test_noop(): pass\n")

# ---- deliberately flawed DAG --------------------------------------------
flawed = {
    "goal": "add TTL support",
    "repo": "fake",
    "nodes": [
        {   # A: cycle with B, edits same file as C without ordering
            "id": "add-ttl-write", "title": "TTL on write",
            "spec": "…", "target_files": ["app/store.py"],
            "provides": [{"name": "Store.set_ttl", "file": "app/store.py",
                          "signature": "def set_ttl(self, k: str, ttl: float) -> None",
                          "description": ""}],
            "requires": ["Store.purge"],          # provided by B (cycle!)
            "depends_on": ["purge-expired"],
            "acceptance_tests": [{
                "file": "tests/test_ttl_write.py",
                # VACUOUS: passes against stubs
                "code": "def test_ttl():\n    assert True\n"}],
            "est_loc": 60,
        },
        {   # B: depends back on A -> cycle; test broken (bad import)
            "id": "purge-expired", "title": "purge expired",
            "spec": "…", "target_files": ["app/purge.py"],
            "provides": [{"name": "Store.purge", "file": "app/purge.py",
                          "signature": "def purge(self) -> int", "description": ""}],
            "requires": ["Store.set_ttl"],
            "depends_on": ["add-ttl-write"],
            "acceptance_tests": [{
                "file": "tests/test_purge.py",
                "code": "from app.nonexistent import thing\n"
                        "def test_purge():\n    assert thing()\n"}],
            "est_loc": 900,                        # too big
        },
        {   # C: hallucinated dir, unprovided require, same file as A
            "id": "ttl-query", "title": "TTL-aware queries",
            "spec": "…",
            "target_files": ["app/store.py", "srcx/queries/ttl.py"],
            "provides": [],
            "requires": ["Index.rebuild"],         # nobody provides
            "depends_on": [],
            "acceptance_tests": [{
                "file": "tests/test_query.py",
                # fails for the WRONG reason (import of missing module)
                "code": "import srcx.queries.ttl as q\n"
                        "def test_q():\n    assert q.filter_live([]) == []\n"}],
            "est_loc": 80,
        },
    ],
    "integration_tests": [],
}

dag = TaskDAG.model_validate(flawed)
report = validate_dag(dag, repo)
print("== structural defects ==")
for d in report.defects:
    print(" ", d)

expected_checks = {"V2.cycle", "V3.path", "V4.unprovided", "V5.overlap", "V6.too_big"}
found = {d.check for d in report.defects}
missing = expected_checks - found
print(f"\nstructural: expected {sorted(expected_checks)}")
print(f"fired     : {sorted(found)}")
assert not missing, f"MISSING: {missing}"

# ---- stub-level checks on a structurally-OK-but-test-flawed DAG ----------
ok_but_bad_tests = {
    "goal": "g", "repo": "fake",
    "nodes": [{
        "id": "n1", "title": "t", "spec": "s",
        "target_files": ["app/feature.py"],
        "provides": [{"name": "do_it", "file": "app/feature.py",
                      "signature": "def do_it(x: int) -> int", "description": ""}],
        "requires": [], "depends_on": [],
        "acceptance_tests": [
            {"file": "tests/test_vacuous.py",
             "code": "def test_v():\n    assert 1 + 1 == 2\n"},        # V10.vacuous
            {"file": "tests/test_broken.py",
             "code": "import missing_mod\ndef test_b(): pass\n"},      # V10.broken
            {"file": "tests/test_good.py",
             "code": "from app.feature import do_it\n"
                     "def test_g():\n    assert do_it(2) == 4\n"}],    # correct: fails w/ NotImplementedError
        "est_loc": 40}],
    "integration_tests": [],
}
dag2 = TaskDAG.model_validate(ok_but_bad_tests)
ws = py_backend.make_stub_workspace(dag2, repo)
defects2 = (py_backend.check_stub_compile(ws, dag2)
            + py_backend.check_tests_fail_right(ws, dag2))
print("\n== stub-level defects ==")
for d in defects2:
    print(" ", d)
found2 = {d.check for d in defects2}
assert "V10.vacuous" in found2, "vacuous test not caught!"
assert "V10.broken_test" in found2, "broken test not caught!"
bad_good = [d for d in defects2 if "test_good.py" in d.message]
assert not bad_good, f"good test wrongly flagged: {bad_good}"

shutil.rmtree(repo); shutil.rmtree(ws)
print("\nSELF-TEST PASSED: all deliberate defects caught, good test untouched.")
