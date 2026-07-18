/**
 * TypeScript mirror of the cockpit backend contract (server/API.md).
 * `TaskDAG` / `TaskNode` / `Defect` mirror conductor/schemas.py exactly
 * (snake_case, model_dump(mode="json")). Do NOT invent fields beyond the
 * contract — the backend is the authority.
 */

export type NodeStatus =
  | "planned"
  | "validated"
  | "ready"
  | "dispatched"
  | "landed"
  | "failed";

export type RunStatus =
  | "awaiting_plan"
  | "plan_invalid"
  | "awaiting_review"
  | "changes_requested"
  | "approved"
  | "dispatching"
  | "integrating"
  | "landed"
  | "failed";

export type Attribution = "planner" | "harness";

export type Severity = "fatal" | "warn";

export type ReviewDecision = "approved" | "changes_requested";

/** A contract one node exposes and others may depend on. */
export interface Interface {
  name: string;
  file: string;
  signature: string;
  description: string;
}

/** An executable test that defines "done" for a node. */
export interface AcceptanceTest {
  file: string;
  code: string;
}

export interface TaskNode {
  id: string;
  title: string;
  spec: string;
  target_files: string[];
  provides: Interface[];
  requires: string[];
  depends_on: string[];
  acceptance_tests: AcceptanceTest[];
  est_loc: number;
  status: NodeStatus;
}

export interface TaskDAG {
  goal: string;
  repo: string;
  nodes: TaskNode[];
  integration_tests: AcceptanceTest[];
}

/** A structural defect from the mechanical validator (V2–V10). */
export interface Defect {
  check: string;
  node_id: string | null;
  severity: string;
  message: string;
}

export interface Review {
  decision: ReviewDecision;
  note: string;
  at: string; // iso8601
}

/** Server-side verification result — never a solver's own claim. */
export interface NodeResult {
  passed: boolean;
  tail: string;
  at: string;
}

export interface NodeState {
  status: NodeStatus;
  review: Review | null;
  result: NodeResult | null;
}

/** A ledger defect: Defect fields + the honest-attribution split. */
export interface LedgerDefect {
  check: string;
  node_id: string | null;
  severity: string;
  message: string;
  attribution: Attribution;
  round: number;
}

export interface RunEvent {
  ts: string; // iso8601
  type: string;
  message: string;
  node_id: string | null;
}
/** Alias to match the contract's `Event` name (RunEvent avoids the DOM clash). */
export type Event = RunEvent;

export interface Integration {
  passed: boolean;
  tail: string;
  at: string;
}

export interface Validation {
  defects: Defect[];
}

export interface RunRecord {
  id: string;
  goal: string;
  repo: string;
  status: RunStatus;
  created_at: string;
  updated_at: string;
  dag: TaskDAG | null;
  validation: Validation | null;
  waves: string[][] | null;
  node_states: Record<string, NodeState>;
  defects: LedgerDefect[];
  plan_review: Review | null;
  integration: Integration | null;
  events: RunEvent[];
}

export interface RunSummary {
  id: string;
  goal: string;
  repo: string;
  status: RunStatus;
  created_at: string;
  updated_at: string;
  node_count: number;
  approved_nodes: number;
  defect_counts: { fatal: number; warn: number };
  attribution_counts: { planner: number; harness: number };
}
