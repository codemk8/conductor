/**
 * Route "/": the flight log. Every run the backend knows about, newest first,
 * with the numbers that matter for triage — status, node counts, how many
 * nodes are approved, the fatal/warn defect split, and the honest
 * planner-vs-harness attribution. Click a row to open its plan.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import * as client from "../api/client";
import { ApiError } from "../api/client";
import type { RunSummary } from "../api/types";
import StatusBadge from "../components/StatusBadge";
import { localDateTime, truncate } from "../lib/format";

export default function RunHistory() {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    client
      .listRuns()
      .then((data) => {
        if (!cancelled) {
          setRuns(data);
          setError(null);
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof ApiError ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="view view--history">
      <header className="view__header">
        <p className="eyebrow">flight log</p>
        <h1 className="view__title">Runs</h1>
        <p className="view__lede">
          Each run is a plan awaiting your clearance. Approve the plan, not the diff.
        </p>
      </header>

      {error && (
        <div className="notice notice--error">
          <p className="notice__title mono">backend unreachable</p>
          <p>{error}</p>
          <p className="notice__hint mono">
            Start it with: python3.13 -m uvicorn server.main:app --port 8788
          </p>
        </div>
      )}

      {!error && runs === null && (
        <div className="notice">
          <p className="mono">Loading runs…</p>
        </div>
      )}

      {!error && runs !== null && runs.length === 0 && (
        <div className="notice notice--empty">
          <p className="notice__title">No runs yet</p>
          <p>
            The flight log is empty. Seed the two real demo DAGs to see the cockpit
            with live data.
          </p>
          <p className="notice__hint mono">make seed</p>
        </div>
      )}

      {!error && runs !== null && runs.length > 0 && (
        <div className="table-wrap">
          <table className="run-table">
            <thead>
              <tr>
                <th>Goal</th>
                <th>Status</th>
                <th className="num">Nodes</th>
                <th className="num">Approved</th>
                <th className="num">Defects</th>
                <th className="num">Attribution</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr
                  key={run.id}
                  className="run-table__row"
                  tabIndex={0}
                  role="link"
                  onClick={() => navigate(`/runs/${run.id}/plan`)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") navigate(`/runs/${run.id}/plan`);
                  }}
                >
                  <td className="run-table__goal">
                    <div className="run-table__goal-text">
                      {truncate(run.goal, 96)}
                    </div>
                    <div className="run-table__id mono">{run.id}</div>
                  </td>
                  <td>
                    <StatusBadge status={run.status} />
                  </td>
                  <td className="num mono">{run.node_count}</td>
                  <td className="num mono">
                    {run.approved_nodes}/{run.node_count}
                  </td>
                  <td className="num mono">
                    <span style={{ color: "var(--sev-fatal)" }}>
                      {run.defect_counts.fatal}
                    </span>
                    {" / "}
                    <span style={{ color: "var(--sev-warn)" }}>
                      {run.defect_counts.warn}
                    </span>
                  </td>
                  <td className="num mono">
                    {run.attribution_counts.planner}p / {run.attribution_counts.harness}h
                  </td>
                  <td className="mono" title={run.updated_at}>
                    {localDateTime(run.updated_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
