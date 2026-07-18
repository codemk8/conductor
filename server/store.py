"""Load/save/list run records under the runs dir. No DB, atomic writes.

Runs dir resolution is intentionally lazy (re-read on every call, not
cached at import time) so tests can monkeypatch CONDUCTOR_UI_RUNS per
tmp_path without needing to reload the module.
"""
from __future__ import annotations

import glob
import json
import os
import uuid

from server.models import RunRecord

# repo root = parent of this file's directory (server/store.py -> <repo>)
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def runs_dir() -> str:
    override = os.environ.get("CONDUCTOR_UI_RUNS")
    d = override if override else os.path.join(_REPO_ROOT, "runs", "ui")
    os.makedirs(d, exist_ok=True)
    return d


def new_run_id() -> str:
    return "run_" + uuid.uuid4().hex[:8]


def path_for(run_id: str) -> str:
    return os.path.join(runs_dir(), f"{run_id}.json")


def exists(run_id: str) -> bool:
    return os.path.isfile(path_for(run_id))


def save(run: RunRecord) -> None:
    """Atomic write: write to a .tmp file then os.replace into place."""
    final_path = path_for(run.id)
    tmp_path = final_path + ".tmp"
    data = run.model_dump(mode="json")
    with open(tmp_path, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_path, final_path)


def load(run_id: str) -> RunRecord | None:
    path = path_for(run_id)
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        data = json.load(f)
    return RunRecord.model_validate(data)


def list_runs() -> list[RunRecord]:
    out: list[RunRecord] = []
    for path in glob.glob(os.path.join(runs_dir(), "*.json")):
        with open(path) as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                continue
        out.append(RunRecord.model_validate(data))
    return out


def get_mtime(run_id: str) -> float | None:
    path = path_for(run_id)
    try:
        return os.path.getmtime(path)
    except FileNotFoundError:
        return None
