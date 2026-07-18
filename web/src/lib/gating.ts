/**
 * The plan-approval gate, in the client, as a PURE function. This is the
 * mechanical mirror of the server gate (server/API.md POST /approve): the UI
 * must derive ALL approve-button state from here — never from ad-hoc checks.
 *
 * The gate opens only when, exactly:
 *   1. a DAG is present,
 *   2. validation has run with ZERO fatal defects (warnings are fine), and
 *   3. EVERY node's review decision is "approved".
 *
 * The server is still the authority (a 409 on approve wins); this just keeps
 * the button honest and tells the reviewer precisely what is blocking.
 */
import type { RunRecord } from "../api/types";

export interface GateResult {
  ok: boolean;
  reasons: string[];
}

export function canApprovePlan(run: RunRecord): GateResult {
  const reasons: string[] = [];

  if (!run.dag) {
    reasons.push("No plan attached yet — nothing to approve.");
    // Without a DAG there are no nodes to review; return early.
    return { ok: false, reasons };
  }

  if (run.validation == null) {
    reasons.push("Validation has not run yet.");
  } else {
    const fatal = run.validation.defects.filter((d) => d.severity === "fatal");
    if (fatal.length > 0) {
      reasons.push(
        `Validation found ${fatal.length} fatal defect${
          fatal.length === 1 ? "" : "s"
        } — resolve before approving.`,
      );
    }
  }

  const unreviewed: string[] = [];
  const changes: string[] = [];
  for (const node of run.dag.nodes) {
    const review = run.node_states[node.id]?.review ?? null;
    if (!review) {
      unreviewed.push(node.id);
    } else if (review.decision !== "approved") {
      changes.push(node.id);
    }
  }

  if (unreviewed.length > 0) {
    reasons.push(
      `${unreviewed.length} node${
        unreviewed.length === 1 ? "" : "s"
      } not yet reviewed: ${unreviewed.join(", ")}`,
    );
  }
  if (changes.length > 0) {
    reasons.push(
      `${changes.length} node${
        changes.length === 1 ? "" : "s"
      } with requested changes: ${changes.join(", ")}`,
    );
  }

  return { ok: reasons.length === 0, reasons };
}

/**
 * True once the plan is approved (or later in its lifecycle), when per-node
 * and plan-level review controls must lock — matching the server's 409 on
 * review/approve after `approved`.
 */
export function isPlanLocked(run: RunRecord): boolean {
  return (
    run.status === "approved" ||
    run.status === "dispatching" ||
    run.status === "integrating" ||
    run.status === "landed" ||
    run.status === "failed"
  );
}
