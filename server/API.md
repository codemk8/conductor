# Conductor UI API contract

Thin FastAPI wrapper over `conductor/` (which stays untouched). Serves the
"architect's cockpit": the DAG is the reviewable artifact — the human
approves the plan, not the diff.

- Base URL: `http://127.0.0.1:8788`, all routes under `/api`.
- Persistence: one JSON file per run at `runs/ui/<run_id>.json`
  (override dir with env `CONDUCTOR_UI_RUNS`). No DB. Atomic writes
  (tmp + rename). `run_id` format: `run_` + 8 hex chars.
- CORS: allow `http://localhost:5173` and `http://127.0.0.1:5173`.
- Run with: `python3.13 -m uvicorn server.main:app --port 8788` (cwd = repo
  root; imports rely on that, same as the rest of the project).

## Data shapes (JSON, snake_case)

`TaskDAG` / `TaskNode` / `Defect` are exactly `conductor/schemas.py`
(`model_dump(mode="json")`).

```
NodeStatus  = "planned" | "validated" | "ready" | "dispatched" | "landed" | "failed"
RunStatus   = "awaiting_plan" | "plan_invalid" | "awaiting_review"
            | "changes_requested" | "approved" | "dispatching"
            | "integrating" | "landed" | "failed"
Attribution = "planner" | "harness"

Review       = { decision: "approved" | "changes_requested", note: string, at: iso8601 }
NodeResult   = { passed: bool, tail: string, at: iso8601 }   // server-side verification, never solver claims
NodeState    = { status: NodeStatus, review: Review | null, result: NodeResult | null }
LedgerDefect = { check, node_id, severity, message,          // = Defect fields
                 attribution: Attribution, round: int }      // honest-attribution split
Event        = { ts: iso8601, type: string, message: string, node_id: string | null }

RunRecord = {
  id, goal, repo, status: RunStatus, created_at, updated_at,
  dag: TaskDAG | null,
  validation: { defects: Defect[] } | null,   // last validator pass (structural V2–V7)
  waves: string[][] | null,                   // topological waves of node ids
  node_states: { [node_id]: NodeState },
  defects: LedgerDefect[],                    // cumulative ledger across rounds
  plan_review: Review | null,
  integration: { passed: bool, tail: string, at: iso8601 } | null,
  events: Event[]
}

RunSummary = { id, goal, repo, status, created_at, updated_at,
               node_count: int, approved_nodes: int,
               defect_counts: { fatal: int, warn: int },
               attribution_counts: { planner: int, harness: int } }
```

## Endpoints

| Method & path | Body | Returns | Notes |
|---|---|---|---|
| GET `/api/health` | — | `{ok: true}` | |
| GET `/api/runs` | — | `RunSummary[]` | newest first |
| POST `/api/runs` | `{goal, repo, dag?, recorded_defects?: LedgerDefect[], validate?: bool=true}` | `RunRecord` 201 | `dag` may be an object or a raw JSON string; parsed via `planner.parse_dag`. Parse failure → status `plan_invalid` with a `V1.schema` ledger defect. No dag → `awaiting_plan`. |
| POST `/api/runs/{id}/dag` | `{dag}` | `RunRecord` | attach/replace DAG; resets all reviews; 409 if run already `approved` or later |
| POST `/api/runs/{id}/validate` | — | `RunRecord` | re-runs `validator.validate_dag` + recomputes waves. 409 if no dag. If the repo path does not exist on this machine, structural repo-grounded checks are skipped and an event records that (seeded demo runs reference the experiment machine's repo). |
| GET `/api/runs/{id}` | — | `RunRecord` | 404 unknown |
| GET `/api/runs/{id}/stream` | — | SSE | `event: run`, `data: RunRecord` on every change (mtime poll ~1s), `: keepalive` comment every 15s |
| POST `/api/runs/{id}/nodes/{node_id}/review` | `{decision, note?}` | `RunRecord` | per-node approve / request-changes. 409 once plan is `approved` or later. |
| POST `/api/runs/{id}/approve` | `{note?}` | `RunRecord` | **the gate.** 409 with `{detail: {reasons: [...]}}` unless: dag present, validation ran with **zero fatal defects**, and **every** node's review decision is `approved`. On success status → `approved`; wave-1 nodes → `ready`. |
| POST `/api/runs/{id}/request-changes` | `{note}` | `RunRecord` | plan-level; status → `changes_requested` |
| POST `/api/runs/{id}/dispatch` | — | `{run: RunRecord, prompts: {[node_id]: string}}` | 409 unless `approved`/`dispatching`. Marks current-wave `ready` nodes → `dispatched`; prompts come from `orchestrator.build_solver_prompt`. Solving happens outside the server (model calls are injected, per the harness design). |
| POST `/api/runs/{id}/nodes/{node_id}/result` | `{passed, tail}` | `RunRecord` | record **server-side** verification. Node → `landed`/`failed`; when a wave fully lands the next wave → `ready`; when all land status → `integrating`. Any failure → run `failed`. |
| POST `/api/runs/{id}/integration` | `{passed, tail}` | `RunRecord` | 409 unless `integrating`; status → `landed`/`failed` |
| POST `/api/runs/{id}/defects/{index}/attribution` | `{attribution}` | `RunRecord` | flip a ledger defect between planner/harness — honest attribution is a human review act (invariant 4) |

Errors are FastAPI-style `{detail: ...}`; gate refusals use 409 and put
machine-readable `reasons: string[]` inside `detail`.

## Seeded demo (`python3.13 -m server.seed`)

Idempotent (re-seeding replaces the two demo runs, keyed by fixed ids
`run_demo0001` / `run_demo0002`):

1. **Experiment 1 — Spark linter** (`runs/dag_round1.json`, 7 nodes):
   status `awaiting_review`, no reviews yet; ledger = the 10 recorded
   round-1 defects from `runs/stub_tsc_defects.json` (round=1,
   attribution=planner, as recorded). This is the live plan-review demo.
2. **Experiment 2 — resume/continue** (`runs/dag_exp2.json`, 5 nodes):
   a clearly-labelled **demo replay**: ledger = the 5 recorded defects from
   `runs/exp2_stub_defects.json`, all nodes reviewed-approved, plan
   approved, waves dispatched and landed, integration passed, status
   `landed`. Every replayed event's message is prefixed `[demo replay]` —
   node results were not produced by live solvers on this machine.
