# Conductor

Orchestration harness for building software features with fleets of AI agents:
a planner model emits a task DAG, mechanical validators prove it buildable,
solver agents implement nodes in dependency waves, and server-side
verification + integration gates every merge. Validated in two end-to-end
experiments against a real ~29k-LOC Next.js repo (see runs/ and the
experiment reports).

## Layout

- `conductor/schemas.py` — pydantic models: TaskDAG, TaskNode, Interface,
  AcceptanceTest, Defect, ValidationReport. THE contract; everything else
  operates on these.
- `conductor/validator.py` — language-agnostic structural checks V2–V7
  (acyclicity, path grounding, interface wiring, file-overlap, granularity,
  test presence).
- `conductor/ts_backend.py` — TypeScript backend: stub workspace generation
  (NotImplementedError stubs + auto-imports), V8/V9 via `tsc --noEmit`,
  V10 via vitest ("every acceptance test must fail against stubs for the
  right reason"). The most battle-tested file — 7 real bugs found and fixed
  across the two experiment runs.
- `conductor/py_backend.py` — same idea for Python repos (pytest/mypy).
  Less exercised.
- `conductor/planner.py` — planner/repair prompt construction, DAG parsing,
  repo digest generation.
- `conductor/orchestrator.py` — plan→validate→repair loop, wave scheduling
  (topological), solver prompt construction, integration runner. Model
  calls are injected as callables; the harness is model-agnostic.
- `selftest.py` — synthetic repo + deliberately flawed DAGs; every validator
  check must fire, and correct tests must NOT be flagged. Run after ANY
  change to validator/backends: `python3 selftest.py`.
- `runs/` — artifacts from the two inkling experiments (prompts, raw DAGs,
  defect ledgers). `runs/ui/` holds the UI server's run records (JSON,
  one file per run; seeded demos are `run_demo0001`/`run_demo0002`).
- `server/` — thin FastAPI wrapper (port 8788) exposing runs, plan review,
  the approve gate, dispatch, and SSE status. Contract: `server/API.md`.
  Wraps conductor/ only — never modifies it. Tests: `python3.13 -m pytest
  server/tests -q`.
- `web/` — the architect's cockpit (Vite 6 + React 19 + Tailwind 4):
  plan-review DAG graph + node review, run timeline, run history.
  `cd web && npm run test / npm run build`.
- `Makefile` — `make dev` (seed once + API + Vite), `make seed`,
  `make test` (selftest + server + web).

## Invariants (do not break)

1. Solver claims are NEVER trusted — node tests re-run server-side.
2. Acceptance tests must fail against stubs for the right reason (V10);
   a test that passes against stubs gates nothing and is a fatal defect.
3. Two nodes may not touch the same file unless dependency-ordered (V5).
4. Defect attribution is honest: harness false-positives are harness bugs,
   not planner defects. The selftest encodes this (good test must not flag).
5. `selftest.py` green before any commit touching conductor/.

## Key learnings baked into the design (from the experiments)

- Strong planners produce mechanically-clean DAGs even from fuzzy specs —
  they compensate by reading the repo (2× tokens). The scarce human act is
  reviewing the DAG's *design decisions* before solvers run.
- Therefore the DAG is the product's central reviewable artifact:
  "approve the plan, not the diff."

## Python env

Python 3.11+ (this machine: use `python3.13`; the default `python3` is 3.9),
`pip install pydantic pytest mypy fastapi "uvicorn[standard]" httpx
--break-system-packages` (or `make setup`, which also does `npm install` in
web/). No packaging yet (no pyproject.toml) — imports assume cwd = repo root
with `sys.path.insert(0, ".")`.
