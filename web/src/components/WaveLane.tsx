/**
 * One dependency wave as a timeline lane: the nodes that fly together, each
 * with its live (effective) status and, once verified server-side, an
 * expandable result tail. Node results are the server's, never the solver's.
 */
import type { NodeState, TaskNode } from "../api/types";
import { localTime } from "../lib/format";
import { effectiveStatus } from "../lib/status";
import StatusBadge from "./StatusBadge";

interface WaveLaneProps {
  wave: number; // 1-based
  nodeIds: string[];
  nodesById: Record<string, TaskNode>;
  nodeStates: Record<string, NodeState>;
  onSelect?: (id: string) => void;
}

export default function WaveLane({
  wave,
  nodeIds,
  nodesById,
  nodeStates,
  onSelect,
}: WaveLaneProps) {
  return (
    <section className="wave-lane">
      <div className="wave-lane__rail">
        <div className="wave-lane__marker mono">W{wave}</div>
        <div className="wave-lane__line" />
      </div>
      <div className="wave-lane__body">
        <p className="eyebrow">wave {wave}</p>
        <ul className="wave-lane__nodes">
          {nodeIds.map((id) => {
            const node = nodesById[id];
            const state = nodeStates[id];
            const status = node
              ? effectiveStatus(node, nodeStates)
              : (state?.status ?? "planned");
            const result = state?.result ?? null;
            return (
              <li key={id} className="flight-strip">
                <button
                  type="button"
                  className="flight-strip__head"
                  onClick={() => onSelect?.(id)}
                  disabled={!onSelect}
                >
                  <span className="flight-strip__title">
                    {node?.title ?? id}
                  </span>
                  <span className="flight-strip__id mono">{id}</span>
                  <StatusBadge status={status} />
                </button>
                {result && (
                  <details className="flight-strip__result">
                    <summary className="mono">
                      <span
                        style={{
                          color: result.passed
                            ? "var(--st-landed)"
                            : "var(--sev-fatal)",
                        }}
                      >
                        {result.passed ? "PASSED" : "FAILED"}
                      </span>
                      <span className="flight-strip__at" title={result.at}>
                        {localTime(result.at)}
                      </span>
                    </summary>
                    {result.tail && <pre className="code-block">{result.tail}</pre>}
                  </details>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
