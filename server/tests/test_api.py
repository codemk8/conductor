"""API test suite. Points CONDUCTOR_UI_RUNS at a fresh tmp_path per test
(store.py resolves the runs dir lazily on every call, so monkeypatching the
env var per-test is sufficient without reimporting the app)."""
from __future__ import annotations

import copy

import pytest
from fastapi.testclient import TestClient

from server.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CONDUCTOR_UI_RUNS", str(tmp_path / "runs_ui"))
    return TestClient(app)


@pytest.fixture
def repo_dir(tmp_path):
    d = tmp_path / "repo"
    (d / "app").mkdir(parents=True)
    (d / "tests").mkdir(parents=True)
    return str(d)


def make_dag(repo: str) -> dict:
    """Tiny 2-node DAG: 'feature' depends on 'core'. Disjoint target files,
    one acceptance test each. Files don't need to exist yet (V3 only checks
    the anchor directory), but 'app/' and 'tests/' must exist in repo."""
    return {
        "goal": "add a tiny feature",
        "repo": repo,
        "nodes": [
            {
                "id": "core",
                "title": "core module",
                "spec": "implement core_fn returning 1",
                "target_files": ["app/core.py"],
                "provides": [{"name": "core_fn", "file": "app/core.py",
                              "signature": "def core_fn() -> int",
                              "description": "core primitive"}],
                "requires": [],
                "depends_on": [],
                "acceptance_tests": [{
                    "file": "tests/test_core.py",
                    "code": "from app.core import core_fn\n\n\n"
                            "def test_core():\n    assert core_fn() == 1\n",
                }],
                "est_loc": 40,
            },
            {
                "id": "feature",
                "title": "feature module",
                "spec": "implement feature_fn using core_fn",
                "target_files": ["app/feature.py"],
                "provides": [{"name": "feature_fn", "file": "app/feature.py",
                              "signature": "def feature_fn() -> int",
                              "description": "feature built on core"}],
                "requires": ["core_fn"],
                "depends_on": ["core"],
                "acceptance_tests": [{
                    "file": "tests/test_feature.py",
                    "code": "from app.feature import feature_fn\n\n\n"
                            "def test_feature():\n    assert feature_fn() == 2\n",
                }],
                "est_loc": 40,
            },
        ],
        "integration_tests": [],
    }


def make_cyclic_dag(repo: str) -> dict:
    """Two nodes depending on each other -> V2.cycle fatal defect."""
    return {
        "goal": "cyclic plan",
        "repo": repo,
        "nodes": [
            {
                "id": "node-a", "title": "a", "spec": "s",
                "target_files": ["app/a.py"], "provides": [], "requires": [],
                "depends_on": ["node-b"],
                "acceptance_tests": [{"file": "tests/test_a.py",
                                       "code": "def test_a():\n    assert True\n"}],
                "est_loc": 40,
            },
            {
                "id": "node-b", "title": "b", "spec": "s",
                "target_files": ["app/b.py"], "provides": [], "requires": [],
                "depends_on": ["node-a"],
                "acceptance_tests": [{"file": "tests/test_b.py",
                                       "code": "def test_b():\n    assert True\n"}],
                "est_loc": 40,
            },
        ],
        "integration_tests": [],
    }


def create_run(client, dag: dict) -> dict:
    resp = client.post("/api/runs", json={
        "goal": dag["goal"], "repo": dag["repo"], "dag": dag,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


# --------------------------------------------------------------- creation
def test_create_run_valid_dag_computes_waves(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)

    assert run["status"] == "awaiting_review"
    assert run["waves"] == [["core"], ["feature"]]
    assert run["validation"]["defects"] == []
    assert set(run["node_states"].keys()) == {"core", "feature"}
    for ns in run["node_states"].values():
        assert ns["status"] == "validated"
        assert ns["review"] is None


# --------------------------------------------------------------- approve gate
def test_approve_refuses_while_unreviewed(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)

    resp = client.post(f"/api/runs/{run['id']}/approve", json={})
    assert resp.status_code == 409
    reasons = resp.json()["detail"]["reasons"]
    assert any("core" in r and "not yet reviewed" in r for r in reasons)
    assert any("feature" in r and "not yet reviewed" in r for r in reasons)


def test_approve_refuses_on_changes_requested_node(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)
    rid = run["id"]

    r = client.post(f"/api/runs/{rid}/nodes/core/review",
                     json={"decision": "approved"})
    assert r.status_code == 200
    r = client.post(f"/api/runs/{rid}/nodes/feature/review",
                     json={"decision": "changes_requested", "note": "needs work"})
    assert r.status_code == 200

    resp = client.post(f"/api/runs/{rid}/approve", json={})
    assert resp.status_code == 409
    reasons = resp.json()["detail"]["reasons"]
    assert any("feature" in r and "requested changes" in r for r in reasons)


def test_approve_refuses_on_fatal_validation_defect(client, repo_dir):
    dag = make_cyclic_dag(repo_dir)
    run = create_run(client, dag)
    rid = run["id"]
    assert any(d["severity"] == "fatal" for d in run["validation"]["defects"])

    for nid in ("node-a", "node-b"):
        r = client.post(f"/api/runs/{rid}/nodes/{nid}/review",
                         json={"decision": "approved"})
        assert r.status_code == 200

    resp = client.post(f"/api/runs/{rid}/approve", json={})
    assert resp.status_code == 409
    reasons = resp.json()["detail"]["reasons"]
    assert any("fatal defect" in r for r in reasons)


# --------------------------------------------------------------- happy path
def test_full_happy_path_to_landed(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)
    rid = run["id"]

    for nid in ("core", "feature"):
        r = client.post(f"/api/runs/{rid}/nodes/{nid}/review",
                         json={"decision": "approved"})
        assert r.status_code == 200

    resp = client.post(f"/api/runs/{rid}/approve", json={"note": "looks good"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "approved"
    assert run["node_states"]["core"]["status"] == "ready"
    assert run["node_states"]["feature"]["status"] == "validated"

    # wave 1: dispatch 'core'
    resp = client.post(f"/api/runs/{rid}/dispatch")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["prompts"].keys()) == {"core"}
    assert "core_fn" in body["prompts"]["core"] or "core" in body["prompts"]["core"]
    assert body["run"]["status"] == "dispatching"
    assert body["run"]["node_states"]["core"]["status"] == "dispatched"

    resp = client.post(f"/api/runs/{rid}/nodes/core/result",
                        json={"passed": True, "tail": "1 passed"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["node_states"]["core"]["status"] == "landed"
    assert run["node_states"]["feature"]["status"] == "ready"
    assert run["status"] == "dispatching"

    # wave 2: dispatch 'feature'
    resp = client.post(f"/api/runs/{rid}/dispatch")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["prompts"].keys()) == {"feature"}
    assert body["run"]["node_states"]["feature"]["status"] == "dispatched"

    resp = client.post(f"/api/runs/{rid}/nodes/feature/result",
                        json={"passed": True, "tail": "1 passed"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["node_states"]["feature"]["status"] == "landed"
    assert run["status"] == "integrating"

    resp = client.post(f"/api/runs/{rid}/integration",
                        json={"passed": True, "tail": "all suites passed"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "landed"
    assert run["integration"]["passed"] is True


def test_failing_node_result_fails_run(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)
    rid = run["id"]

    for nid in ("core", "feature"):
        client.post(f"/api/runs/{rid}/nodes/{nid}/review",
                    json={"decision": "approved"})
    client.post(f"/api/runs/{rid}/approve", json={})
    client.post(f"/api/runs/{rid}/dispatch")

    resp = client.post(f"/api/runs/{rid}/nodes/core/result",
                        json={"passed": False, "tail": "AssertionError"})
    assert resp.status_code == 200
    run = resp.json()
    assert run["status"] == "failed"
    assert run["node_states"]["core"]["status"] == "failed"


# --------------------------------------------------------------- attribution
def test_attribution_flip_survives_reload(client):
    resp = client.post("/api/runs", json={
        "goal": "ledger only", "repo": "/nonexistent/repo",
        "recorded_defects": [
            {"check": "V8.stub_compile", "node_id": "core", "severity": "fatal",
             "message": "boom", "attribution": "planner", "round": 1},
        ],
    })
    assert resp.status_code == 201
    run = resp.json()
    rid = run["id"]
    assert run["defects"][0]["attribution"] == "planner"

    resp = client.post(f"/api/runs/{rid}/defects/0/attribution",
                        json={"attribution": "harness"})
    assert resp.status_code == 200
    assert resp.json()["defects"][0]["attribution"] == "harness"

    resp = client.get(f"/api/runs/{rid}")
    assert resp.status_code == 200
    assert resp.json()["defects"][0]["attribution"] == "harness"


# --------------------------------------------------------------- locking
def test_review_after_approve_is_409(client, repo_dir):
    dag = make_dag(repo_dir)
    run = create_run(client, dag)
    rid = run["id"]

    for nid in ("core", "feature"):
        client.post(f"/api/runs/{rid}/nodes/{nid}/review",
                    json={"decision": "approved"})
    resp = client.post(f"/api/runs/{rid}/approve", json={})
    assert resp.status_code == 200

    resp = client.post(f"/api/runs/{rid}/nodes/core/review",
                       json={"decision": "approved"})
    assert resp.status_code == 409


# --------------------------------------------------------------- listing
def test_list_runs_newest_first(client, repo_dir):
    dag1 = make_dag(repo_dir)
    dag2 = copy.deepcopy(dag1)
    dag2["goal"] = "second run"
    r1 = create_run(client, dag1)
    r2 = create_run(client, dag2)

    resp = client.get("/api/runs")
    assert resp.status_code == 200
    summaries = resp.json()
    ids = [s["id"] for s in summaries]
    assert ids.index(r2["id"]) < ids.index(r1["id"])
    s2 = next(s for s in summaries if s["id"] == r2["id"])
    assert s2["node_count"] == 2
    assert s2["approved_nodes"] == 0
