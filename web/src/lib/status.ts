/**
 * Status vocabulary. Every status — node or run — maps to exactly one of the
 * six colour tokens, so status is a single, consistent visual language.
 * The CSS var name is `--st-<token>`; components pass it as `--tone`.
 */
import type { NodeStatus, RunStatus, NodeState, TaskNode } from "../api/types";

export type StatusToken =
  | "planned"
  | "validated"
  | "ready"
  | "dispatched"
  | "landed"
  | "failed";

const TOKEN: Record<NodeStatus | RunStatus, StatusToken> = {
  // node statuses map to themselves
  planned: "planned",
  validated: "validated",
  ready: "ready",
  dispatched: "dispatched",
  landed: "landed",
  failed: "failed",
  // run statuses borrow the closest-in-meaning token
  awaiting_plan: "planned",
  plan_invalid: "failed",
  awaiting_review: "validated",
  changes_requested: "dispatched",
  approved: "ready",
  dispatching: "dispatched",
  integrating: "validated",
};

export function statusToken(status: NodeStatus | RunStatus): StatusToken {
  return TOKEN[status] ?? "planned";
}

/** CSS custom-property reference for a status colour. */
export function statusVar(status: NodeStatus | RunStatus): string {
  return `var(--st-${statusToken(status)})`;
}

/** Human label: "awaiting_review" → "awaiting review". */
export function statusLabel(status: string): string {
  return status.replace(/_/g, " ");
}

/**
 * Effective node status: the live node_states overlay wins over the DAG's
 * static status (server/API.md: node_states[id].status falls back to node).
 */
export function effectiveStatus(
  node: TaskNode,
  states: Record<string, NodeState>,
): NodeStatus {
  return states[node.id]?.status ?? node.status;
}
