/**
 * Route "/runs/:id/timeline": the run in flight. Dependency waves top to
 * bottom with live node statuses and server-side result tails, the
 * integration gate, the defect ledger, and the append-only event log
 * (newest last, auto-scrolled). Everything here reflects server truth.
 */
import { useEffect, useMemo, useRef } from "react";
import { useParams } from "react-router-dom";
import * as client from "../api/client";
import type { Attribution, TaskNode } from "../api/types";
import { useRun } from "../api/useRun";
import WaveLane from "../components/WaveLane";
import DefectLedger from "../components/DefectLedger";
import { localTime } from "../lib/format";

export default function RunTimeline() {
  const { id } = useParams<{ id: string }>();
  const { run, error, loading, mutate } = useRun(id);
  const logRef = useRef<HTMLOListElement | null>(null);

  const nodesById = useMemo<Record<string, TaskNode>>(() => {
    const map: Record<string, TaskNode> = {};
    for (const n of run?.dag?.nodes ?? []) map[n.id] = n;
    return map;
  }, [run?.dag]);

  const eventCount = run?.events.length ?? 0;
  // Auto-scroll the log to the newest entry.
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [eventCount]);

  async function handleAttribution(index: number, attribution: Attribution) {
    if (!run) return;
    try {
      mutate(await client.setAttribution(run.id, index, { attribution }));
    } catch {
      /* surfaced elsewhere; keep the timeline resilient */
    }
  }

  if (loading && !run) {
    return (
      <div className="view">
        <div className="notice">
          <p className="mono">Loading timeline…</p>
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
        </div>
      </div>
    );
  }

  const waves = run.waves ?? [];

  return (
    <div className="view view--timeline">
      <header className="view__header">
        <p className="eyebrow">flight timeline</p>
        <h1 className="view__title">Waves</h1>
      </header>

      {waves.length === 0 ? (
        <div className="notice notice--empty">
          <p>No waves yet — the plan has not been validated into dispatch waves.</p>
        </div>
      ) : (
        <div className="timeline">
          {waves.map((wave, i) => (
            <WaveLane
              key={i}
              wave={i + 1}
              nodeIds={wave}
              nodesById={nodesById}
              nodeStates={run.node_states}
            />
          ))}
        </div>
      )}

      <section className="timeline__integration">
        <p className="eyebrow">integration</p>
        {run.integration ? (
          <div
            className="verify-block"
            style={{
              borderColor: run.integration.passed
                ? "var(--st-landed)"
                : "var(--sev-fatal)",
            }}
          >
            <div className="verify-head mono">
              <span
                style={{
                  color: run.integration.passed
                    ? "var(--st-landed)"
                    : "var(--sev-fatal)",
                }}
              >
                {run.integration.passed ? "INTEGRATION PASSED" : "INTEGRATION FAILED"}
              </span>
              <span className="verify-at" title={run.integration.at}>
                {localTime(run.integration.at)}
              </span>
            </div>
            {run.integration.tail && (
              <pre className="code-block">{run.integration.tail}</pre>
            )}
          </div>
        ) : (
          <p className="timeline__pending mono">
            Not run yet — integration gates the final merge once all waves land.
          </p>
        )}
      </section>

      <section className="timeline__ledger">
        <DefectLedger defects={run.defects} onAttribution={handleAttribution} />
      </section>

      <section className="timeline__log">
        <p className="eyebrow">event log</p>
        <ol className="event-log" ref={logRef}>
          {run.events.length === 0 && (
            <li className="event-log__empty mono">No events recorded.</li>
          )}
          {run.events.map((ev, i) => (
            <li key={i} className="event-log__row">
              <span className="event-log__ts mono" title={ev.ts}>
                {localTime(ev.ts)}
              </span>
              <span className="event-log__type mono">{ev.type}</span>
              <span className="event-log__msg">
                {ev.message}
                {ev.node_id && (
                  <span className="event-log__node mono"> [{ev.node_id}]</span>
                )}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
