/**
 * Route "/runs/:id/plan" — the heart of the cockpit. The DAG board dominates;
 * the inspector sits on the right; a review bar carries the gate. The plan
 * [Approve] button derives its enabled state from ONE place: canApprovePlan()
 * (the mechanical mirror of the server gate). The server is still the
 * authority — a 409 renders its reasons verbatim.
 */
import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import * as client from "../api/client";
import { ApiError } from "../api/client";
import type { Attribution, ReviewDecision, RunRecord } from "../api/types";
import { useRun } from "../api/useRun";
import { canApprovePlan, isPlanLocked } from "../lib/gating";
import DagGraph from "../components/DagGraph";
import NodePanel from "../components/NodePanel";
import DefectLedger from "../components/DefectLedger";

function errMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}

function approvedCount(run: RunRecord): number {
  const nodes = run.dag?.nodes ?? [];
  return nodes.filter(
    (n) => run.node_states[n.id]?.review?.decision === "approved",
  ).length;
}

export default function PlanReview() {
  const { id } = useParams<{ id: string }>();
  const { run, error, loading, mutate } = useRun(id);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [serverReasons, setServerReasons] = useState<string[]>([]);
  const [actionError, setActionError] = useState<string | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [planBusy, setPlanBusy] = useState(false);
  const [changeNote, setChangeNote] = useState("");
  const [attrBusy, setAttrBusy] = useState<number | null>(null);

  const nodes = run?.dag?.nodes ?? [];

  // Auto-select the first node so the inspector is never blank on load.
  useEffect(() => {
    if (!run) return;
    const exists = selectedId && nodes.some((n) => n.id === selectedId);
    if (!exists) setSelectedId(nodes[0]?.id ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.id, nodes.length]);

  const gate = useMemo(
    () => (run ? canApprovePlan(run) : { ok: false, reasons: [] }),
    [run],
  );
  const locked = run ? isPlanLocked(run) : false;
  const selectedNode = nodes.find((n) => n.id === selectedId) ?? null;

  async function handleReview(decision: ReviewDecision, note: string) {
    if (!run || !selectedId) return;
    setReviewBusy(true);
    setActionError(null);
    try {
      mutate(await client.reviewNode(run.id, selectedId, { decision, note }));
    } catch (e) {
      setActionError(errMessage(e));
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleApprove() {
    if (!run) return;
    setPlanBusy(true);
    setServerReasons([]);
    setActionError(null);
    try {
      mutate(await client.approvePlan(run.id, {}));
    } catch (e) {
      if (e instanceof ApiError && e.reasons.length) setServerReasons(e.reasons);
      else setActionError(errMessage(e));
    } finally {
      setPlanBusy(false);
    }
  }

  async function handleRequestChanges() {
    if (!run || changeNote.trim().length === 0) return;
    setPlanBusy(true);
    setActionError(null);
    try {
      mutate(await client.requestChanges(run.id, { note: changeNote.trim() }));
      setChangeNote("");
    } catch (e) {
      setActionError(errMessage(e));
    } finally {
      setPlanBusy(false);
    }
  }

  async function handleAttribution(index: number, attribution: Attribution) {
    if (!run) return;
    setAttrBusy(index);
    setActionError(null);
    try {
      mutate(await client.setAttribution(run.id, index, { attribution }));
    } catch (e) {
      setActionError(errMessage(e));
    } finally {
      setAttrBusy(null);
    }
  }

  if (loading && !run) {
    return (
      <div className="view">
        <div className="notice">
          <p className="mono">Loading plan…</p>
        </div>
      </div>
    );
  }

  if (error && !run) {
    return (
      <div className="view">
        <div className="notice notice--error">
          <p className="notice__title mono">could not load run</p>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (!run) {
    return (
      <div className="view">
        <div className="notice notice--empty">
          <p className="notice__title">Run not found</p>
          <p>No run with id {id}. It may have been removed.</p>
        </div>
      </div>
    );
  }

  const total = nodes.length;
  const approved = approvedCount(run);

  return (
    <div className="plan">
      <div className="plan__main">
        <div className="plan__board panel">
          <DagGraph
            nodes={nodes}
            waves={run.waves}
            nodeStates={run.node_states}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        </div>

        <div className="review-bar panel" role="region" aria-label="Plan review gate">
          <div className="review-bar__progress">
            <p className="eyebrow">clearance</p>
            <p className="review-bar__count mono" data-testid="approve-progress">
              {approved} of {total} nodes approved
            </p>
          </div>

          <div className="review-bar__reasons">
            {locked ? (
              <p className="review-bar__ok mono">
                ✓ Plan {run.plan_review?.decision === "approved" ? "approved" : run.status}
                {run.status === "changes_requested" ? "" : " — cleared for dispatch"}
              </p>
            ) : gate.ok ? (
              <p className="review-bar__ok mono">
                ✓ All checks clear — the plan can be approved.
              </p>
            ) : (
              <ul className="reasons" aria-label="Why the plan cannot be approved yet">
                {gate.reasons.map((reason) => (
                  <li key={reason} className="reasons__item">
                    {reason}
                  </li>
                ))}
              </ul>
            )}
            {serverReasons.length > 0 && (
              <ul className="reasons reasons--server" aria-label="Server refused approval">
                <li className="reasons__server-title mono">server refused (409):</li>
                {serverReasons.map((reason) => (
                  <li key={reason} className="reasons__item">
                    {reason}
                  </li>
                ))}
              </ul>
            )}
            {actionError && <p className="review-bar__error mono">{actionError}</p>}
          </div>

          <div className="review-bar__actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={!gate.ok || locked || planBusy}
              title={
                locked
                  ? "The plan is already approved."
                  : gate.ok
                    ? "Clear the plan for dispatch"
                    : "Resolve the blocking items above first"
              }
              onClick={handleApprove}
            >
              Approve plan
            </button>
            <div className="review-bar__reject">
              <input
                className="review-bar__note"
                placeholder="Note (required)"
                value={changeNote}
                onChange={(e) => setChangeNote(e.target.value)}
                disabled={locked || planBusy}
                aria-label="Plan change request note"
              />
              <button
                type="button"
                className="btn btn-danger"
                disabled={locked || planBusy || changeNote.trim().length === 0}
                title={
                  locked
                    ? "The plan is already approved."
                    : changeNote.trim().length === 0
                      ? "Describe the change you want"
                      : "Send the plan back to the planner"
                }
                onClick={handleRequestChanges}
              >
                Request changes
              </button>
            </div>
          </div>
        </div>

        <details className="plan__ledger panel" open={run.defects.length > 0}>
          <summary className="plan__ledger-summary">
            <span className="eyebrow">defect ledger</span>
            <span className="mono plan__ledger-count">{run.defects.length}</span>
          </summary>
          <div className="plan__ledger-body">
            <DefectLedger
              defects={run.defects}
              onAttribution={handleAttribution}
              busyIndex={attrBusy}
            />
          </div>
        </details>
      </div>

      <NodePanel
        node={selectedNode}
        state={selectedNode ? run.node_states[selectedNode.id] : undefined}
        locked={locked}
        busy={reviewBusy}
        onReview={handleReview}
      />
    </div>
  );
}
