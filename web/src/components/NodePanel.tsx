/**
 * Inspector for the selected node: the reviewable contract in full — spec,
 * provided/required interfaces, target files, acceptance tests, and the
 * server-side verification result if any — plus the per-node review controls.
 * Controls lock once the plan is approved (or later), with a tooltip saying
 * why. Fetching lives in the view; this component is controlled by props.
 */
import { useEffect, useState } from "react";
import type { NodeState, ReviewDecision, TaskNode } from "../api/types";
import { localTime } from "../lib/format";
import StatusBadge from "./StatusBadge";
import { effectiveStatus } from "../lib/status";

interface NodePanelProps {
  node: TaskNode | null;
  state: NodeState | undefined;
  /** True once the plan is approved/later: review controls are frozen. */
  locked: boolean;
  onReview: (decision: ReviewDecision, note: string) => void;
  busy?: boolean;
}

const LOCK_HINT =
  "The plan is approved — reviews are frozen. Request changes on the plan to reopen.";

export default function NodePanel({
  node,
  state,
  locked,
  onReview,
  busy,
}: NodePanelProps) {
  const [note, setNote] = useState("");

  // Reset the note when switching nodes.
  useEffect(() => {
    setNote("");
  }, [node?.id]);

  if (!node) {
    return (
      <aside className="node-panel node-panel--empty">
        <p className="eyebrow">inspector</p>
        <p className="node-panel__hint">
          Select a node on the board to inspect its contract and record a review.
        </p>
      </aside>
    );
  }

  const status = effectiveStatus(node, state ? { [node.id]: state } : {});
  const review = state?.review ?? null;
  const result = state?.result ?? null;

  return (
    <aside className="node-panel" aria-label={`Node ${node.id}`}>
      <header className="node-panel__head">
        <div className="node-panel__title-row">
          <h2 className="node-panel__title">{node.title}</h2>
          <StatusBadge status={status} />
        </div>
        <div className="node-panel__id mono">{node.id}</div>
        <div className="node-panel__meta mono">
          <span>≈ {node.est_loc} LOC</span>
          {node.depends_on.length > 0 && (
            <span>depends on {node.depends_on.join(", ")}</span>
          )}
        </div>
        {review && (
          <div
            className="node-panel__review-flag"
            style={{
              color:
                review.decision === "approved"
                  ? "var(--st-landed)"
                  : "var(--sev-warn)",
            }}
          >
            {review.decision === "approved" ? "✓ approved" : "✎ changes requested"}
            {review.note ? ` — ${review.note}` : ""}
            <span className="node-panel__review-at mono" title={review.at}>
              {" "}
              {localTime(review.at)}
            </span>
          </div>
        )}
      </header>

      <div className="node-panel__scroll">
        <section className="node-panel__section">
          <p className="eyebrow">spec</p>
          <div className="spec-body">{node.spec}</div>
        </section>

        {node.provides.length > 0 && (
          <section className="node-panel__section">
            <p className="eyebrow">provides</p>
            <ul className="iface-list">
              {node.provides.map((iface) => (
                <li key={iface.name} className="iface">
                  <div className="iface__name mono">{iface.name}</div>
                  <div className="iface__file mono">{iface.file}</div>
                  <code className="iface__sig mono">{iface.signature}</code>
                  {iface.description && (
                    <p className="iface__desc">{iface.description}</p>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}

        {node.requires.length > 0 && (
          <section className="node-panel__section">
            <p className="eyebrow">requires</p>
            <div className="tag-row">
              {node.requires.map((r) => (
                <span key={r} className="tag mono">
                  {r}
                </span>
              ))}
            </div>
          </section>
        )}

        <section className="node-panel__section">
          <p className="eyebrow">target files</p>
          <ul className="file-list">
            {node.target_files.map((f) => (
              <li key={f} className="mono">
                {f}
              </li>
            ))}
          </ul>
        </section>

        {node.acceptance_tests.length > 0 && (
          <section className="node-panel__section">
            <p className="eyebrow">acceptance tests</p>
            {node.acceptance_tests.map((t) => (
              <details key={t.file} className="test-details">
                <summary className="test-summary mono">
                  <span className="test-caret">▸</span> {t.file}
                </summary>
                <pre className="code-block">{t.code}</pre>
              </details>
            ))}
          </section>
        )}

        {result && (
          <section className="node-panel__section">
            <p className="eyebrow">verification</p>
            <div
              className="verify-block"
              style={{
                borderColor: result.passed
                  ? "var(--st-landed)"
                  : "var(--sev-fatal)",
              }}
            >
              <div className="verify-head mono">
                <span
                  style={{
                    color: result.passed ? "var(--st-landed)" : "var(--sev-fatal)",
                  }}
                >
                  {result.passed ? "PASSED" : "FAILED"}
                </span>
                <span className="verify-at" title={result.at}>
                  {localTime(result.at)}
                </span>
              </div>
              {result.tail && <pre className="code-block">{result.tail}</pre>}
            </div>
          </section>
        )}
      </div>

      <footer className="node-panel__controls">
        <textarea
          className="node-panel__note"
          placeholder="Review note (required to request changes)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          disabled={locked || busy}
          rows={2}
          aria-label="Review note"
        />
        <div className="node-panel__buttons">
          <button
            type="button"
            className="btn btn-primary"
            disabled={locked || busy}
            title={locked ? LOCK_HINT : "Approve this node's contract"}
            onClick={() => onReview("approved", note.trim())}
          >
            Approve
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={locked || busy || note.trim().length === 0}
            title={
              locked
                ? LOCK_HINT
                : note.trim().length === 0
                  ? "Add a note describing the change you want"
                  : "Request changes to this node"
            }
            onClick={() => onReview("changes_requested", note.trim())}
          >
            Request changes
          </button>
        </div>
        {locked && <p className="node-panel__lock mono">{LOCK_HINT}</p>}
      </footer>
    </aside>
  );
}
