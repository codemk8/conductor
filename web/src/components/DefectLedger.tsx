/**
 * The honest-attribution ledger. Every defect the harness ever raised, with
 * an explicit planner ↔ harness attribution the reviewer can flip. Invariant
 * 4: harness false-positives are HARNESS bugs, not planner defects — so the
 * split is a deliberate human review act, surfaced here, not hidden.
 */
import { useMemo, useState } from "react";
import type { Attribution, LedgerDefect } from "../api/types";
import { truncate } from "../lib/format";

interface DefectLedgerProps {
  defects: LedgerDefect[];
  /** Flip a defect (by its index in the cumulative ledger) planner↔harness. */
  onAttribution?: (index: number, attribution: Attribution) => void;
  busyIndex?: number | null;
}

interface Indexed {
  defect: LedgerDefect;
  index: number;
}

const ATTRIBUTION_HELP =
  "Harness false-positives are harness bugs, not planner defects. Flip the attribution when a check misfired.";

export default function DefectLedger({
  defects,
  onAttribution,
  busyIndex,
}: DefectLedgerProps) {
  const [expanded, setExpanded] = useState<Set<number>>(new Set());

  const rounds = useMemo(() => {
    const indexed: Indexed[] = defects.map((defect, index) => ({ defect, index }));
    const byRound = new Map<number, Indexed[]>();
    for (const item of indexed) {
      const list = byRound.get(item.defect.round) ?? [];
      list.push(item);
      byRound.set(item.defect.round, list);
    }
    return [...byRound.entries()].sort((a, b) => a[0] - b[0]);
  }, [defects]);

  const counts = useMemo(() => {
    let planner = 0;
    let harness = 0;
    let fatal = 0;
    let warn = 0;
    for (const d of defects) {
      if (d.attribution === "planner") planner += 1;
      else harness += 1;
      if (d.severity === "fatal") fatal += 1;
      else if (d.severity === "warn") warn += 1;
    }
    return { planner, harness, fatal, warn };
  }, [defects]);

  if (defects.length === 0) {
    return (
      <div className="ledger ledger--empty">
        <p className="eyebrow">defect ledger</p>
        <p className="ledger__clean">Clean — the validator raised no defects.</p>
      </div>
    );
  }

  const toggle = (index: number) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  return (
    <div className="ledger">
      <header className="ledger__head">
        <p className="eyebrow">defect ledger</p>
        <div className="ledger__counts mono">
          <span className="ledger__count" style={{ color: "var(--sev-fatal)" }}>
            {counts.fatal} fatal
          </span>
          <span className="ledger__count" style={{ color: "var(--sev-warn)" }}>
            {counts.warn} warn
          </span>
          <span className="ledger__sep">·</span>
          <span className="ledger__count">{counts.planner} planner</span>
          <span className="ledger__count">{counts.harness} harness</span>
        </div>
      </header>
      <p className="ledger__help">{ATTRIBUTION_HELP}</p>

      {rounds.map(([round, items]) => (
        <section key={round} className="ledger__round">
          <div className="ledger__round-label mono">round {round}</div>
          <ul className="ledger__rows">
            {items.map(({ defect, index }) => {
              const isOpen = expanded.has(index);
              const long = defect.message.length > 96;
              return (
                <li key={index} className="ledger-row">
                  <div className="ledger-row__top">
                    <span
                      className="chip"
                      style={
                        {
                          "--tone":
                            defect.severity === "fatal"
                              ? "var(--sev-fatal)"
                              : "var(--sev-warn)",
                        } as React.CSSProperties
                      }
                    >
                      <span className="chip__led" aria-hidden="true" />
                      {defect.severity}
                    </span>
                    <span className="ledger-row__check mono">{defect.check}</span>
                    {defect.node_id && (
                      <span className="ledger-row__node mono">[{defect.node_id}]</span>
                    )}
                  </div>

                  <pre
                    className={`ledger-row__msg mono${isOpen ? " is-open" : ""}`}
                    onClick={() => long && toggle(index)}
                    title={long ? (isOpen ? "Collapse" : "Click to expand") : undefined}
                  >
                    {isOpen || !long ? defect.message : truncate(defect.message, 96)}
                  </pre>

                  <div className="ledger-row__attr">
                    <span className="ledger-row__attr-label mono">attribution</span>
                    <div className="seg" role="group" aria-label="Attribution">
                      {(["planner", "harness"] as const).map((option) => (
                        <button
                          key={option}
                          type="button"
                          className={`seg__btn mono${
                            defect.attribution === option ? " is-active" : ""
                          }`}
                          aria-pressed={defect.attribution === option}
                          disabled={!onAttribution || busyIndex === index}
                          onClick={() =>
                            defect.attribution !== option &&
                            onAttribution?.(index, option)
                          }
                        >
                          {option}
                        </button>
                      ))}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
