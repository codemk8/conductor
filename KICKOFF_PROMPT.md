# Paste this as your first Claude Code prompt

Read CLAUDE.md first. I want to add a frontend interface to Conductor — the
"architect's cockpit." Design it around the project's core finding: the DAG
is the reviewable artifact; the human approves the plan, not the diff.

Build, in this order:

1. **A thin FastAPI backend** (`server/`) wrapping the existing Python
   modules: endpoints to create a run (goal + repo path), fetch the parsed
   TaskDAG + ValidationReport, approve/reject the plan, and stream run
   status (nodes: planned → validated → dispatched → landed/failed).
   Persist runs as JSON under runs/ (no DB yet). Do NOT modify the
   conductor/ core; wrap it.

2. **A React frontend** (`web/`, Vite + TypeScript + Tailwind) with three
   views:
   - **Plan review** (the heart): render the task DAG as an interactive
     graph (nodes colored by status, edges = depends_on), with a side panel
     showing the selected node's spec, contracts, target files, and
     acceptance tests — plus per-node Approve / Request-changes controls
     and a plan-level Approve button that gates dispatch.
   - **Run timeline**: waves, live node statuses, defect ledger with the
     honest attribution split (planner vs harness), verification results.
   - **Run history**: list of past runs from runs/, linking into the above.

3. **Wire-up**: `make dev` (or npm scripts) that starts both; a seeded demo
   using the two real DAGs in runs/dag_round1.json and runs/dag_exp2.json
   so the UI works with real data immediately.

Constraints: keep conductor/ untouched except adding pure accessor helpers
if needed; selftest.py must stay green; the DAG graph component should
handle 50+ nodes (the next experiment scale). Write component tests for the
plan-review view's approve-gating logic.

Start by proposing the API shape and the frontend file structure, then build.
