/** A status chip: an LED + the status word, coloured by the status token. */
import type { CSSProperties } from "react";
import type { NodeStatus, RunStatus } from "../api/types";
import { statusLabel, statusVar } from "../lib/status";

interface StatusBadgeProps {
  status: NodeStatus | RunStatus;
  large?: boolean;
  title?: string;
}

export default function StatusBadge({ status, large, title }: StatusBadgeProps) {
  const style = { "--tone": statusVar(status) } as CSSProperties;
  return (
    <span
      className={`chip${large ? " chip--lg" : ""}`}
      style={style}
      title={title ?? `status: ${status}`}
      data-status={status}
    >
      <span className="chip__led" aria-hidden="true" />
      {statusLabel(status)}
    </span>
  );
}
