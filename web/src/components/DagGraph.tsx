/**
 * The DAG board — the signature instrument. A hand-rolled SVG graph (no
 * libraries): flight-strip nodes coloured by effective status, depends_on
 * edges as flight paths with arrowheads, wheel-zoom + drag-pan driven by a
 * single transform state. Layout is the pure O(n+e) layoutDag(); there is no
 * per-node React state, so it stays smooth at 50+ nodes.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent as ReactPointerEvent } from "react";
import type { NodeState, TaskNode } from "../api/types";
import { effectiveStatus, statusVar } from "../lib/status";
import { truncate } from "../lib/format";
import { layoutDag, MARGIN, NODE_H, NODE_W } from "../lib/layout";

interface DagGraphProps {
  nodes: TaskNode[];
  waves: string[][] | null;
  nodeStates: Record<string, NodeState>;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

interface View {
  x: number;
  y: number;
  k: number;
}

const MIN_K = 0.2;
const MAX_K = 2.5;

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function reviewGlyph(state: NodeState | undefined): string {
  const decision = state?.review?.decision;
  if (decision === "approved") return "✓";
  if (decision === "changes_requested") return "✎";
  return "·";
}

export default function DagGraph({
  nodes,
  waves,
  nodeStates,
  selectedId,
  onSelect,
}: DagGraphProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [view, setView] = useState<View>({ x: MARGIN, y: MARGIN, k: 1 });
  const viewRef = useRef(view);
  viewRef.current = view;

  const layout = useMemo(() => layoutDag(nodes, waves), [nodes, waves]);

  // Neighbours of the selected node: which edges/nodes to emphasize.
  const { activeEdges, neighbourNodes } = useMemo(() => {
    const edges = new Set<number>();
    const nbr = new Set<string>();
    if (selectedId) {
      layout.edges.forEach((e, i) => {
        if (e.from === selectedId || e.to === selectedId) {
          edges.add(i);
          nbr.add(e.from);
          nbr.add(e.to);
        }
      });
    }
    return { activeEdges: edges, neighbourNodes: nbr };
  }, [layout.edges, selectedId]);

  const fitView = useCallback((): View => {
    const el = containerRef.current;
    if (!el || layout.width === 0) return { x: MARGIN, y: MARGIN, k: 1 };
    const cw = el.clientWidth || 800;
    const ch = el.clientHeight || 600;
    const k = clamp(
      Math.min(cw / layout.width, ch / layout.height, 1.1) * 0.94,
      MIN_K,
      1.1,
    );
    return {
      x: (cw - layout.width * k) / 2,
      y: (ch - layout.height * k) / 2,
      k,
    };
  }, [layout.width, layout.height]);

  // Re-fit when the graph identity changes (new run / node count).
  const fitKey = `${nodes.length}:${nodes[0]?.id ?? ""}:${
    nodes[nodes.length - 1]?.id ?? ""
  }`;
  useEffect(() => {
    setView(fitView());
    // Only re-fit on identity change, not on every fitView identity churn.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey]);

  // Non-passive wheel zoom, anchored on the cursor.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = svg.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      setView((v) => {
        const factor = Math.exp(-e.deltaY * 0.0015);
        const k = clamp(v.k * factor, MIN_K, MAX_K);
        const ratio = k / v.k;
        return { k, x: px - (px - v.x) * ratio, y: py - (py - v.y) * ratio };
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  const dragging = useRef<{ sx: number; sy: number; ox: number; oy: number } | null>(
    null,
  );

  const onPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    // Panning starts on empty canvas only; node clicks select.
    if ((e.target as Element).closest("[data-node]")) return;
    const v = viewRef.current;
    dragging.current = { sx: e.clientX, sy: e.clientY, ox: v.x, oy: v.y };
    svgRef.current?.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const d = dragging.current;
    if (!d) return;
    setView((v) => ({
      ...v,
      x: d.ox + (e.clientX - d.sx),
      y: d.oy + (e.clientY - d.sy),
    }));
  };
  const endPan = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (dragging.current) {
      dragging.current = null;
      svgRef.current?.releasePointerCapture(e.pointerId);
    }
  };

  if (nodes.length === 0) {
    return (
      <div ref={containerRef} className="dag-canvas dag-canvas--empty">
        <p className="eyebrow">no plan attached</p>
      </div>
    );
  }

  return (
    <div ref={containerRef} className="dag-canvas">
      <div className="dag-controls">
        <button
          type="button"
          className="btn dag-fit"
          onClick={() => setView(fitView())}
          title="Fit the whole DAG in view"
        >
          fit
        </button>
        <span className="dag-zoom mono">{Math.round(view.k * 100)}%</span>
      </div>
      <svg
        ref={svgRef}
        className="dag-svg"
        width="100%"
        height="100%"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endPan}
        onPointerCancel={endPan}
        role="group"
        aria-label="Task DAG"
      >
        <defs>
          <marker
            id="arrow-faint"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 9 5 L 0 9 z" fill="var(--line-strong)" />
          </marker>
          <marker
            id="arrow-active"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="8"
            markerHeight="8"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 9 5 L 0 9 z" fill="var(--accent)" />
          </marker>
        </defs>

        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {/* Edges (behind nodes) */}
          {layout.edges.map((edge, i) => {
            const [a, b] = edge.points;
            const dx = Math.max(28, (b.x - a.x) * 0.5);
            const d = `M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`;
            const active = activeEdges.has(i);
            return (
              <path
                key={`${edge.from}->${edge.to}`}
                d={d}
                fill="none"
                stroke={active ? "var(--accent)" : "var(--line-strong)"}
                strokeWidth={active ? 2 : 1.25}
                opacity={selectedId && !active ? 0.35 : 1}
                markerEnd={`url(#${active ? "arrow-active" : "arrow-faint"})`}
              />
            );
          })}

          {/* Nodes */}
          {nodes.map((node) => {
            const pos = layout.positions.get(node.id);
            if (!pos) return null;
            const state = nodeStates[node.id];
            const status = effectiveStatus(node, nodeStates);
            const tone = statusVar(status);
            const selected = node.id === selectedId;
            const dimmed =
              Boolean(selectedId) && !selected && !neighbourNodes.has(node.id);
            const glyphColor = state?.review
              ? state.review.decision === "approved"
                ? "var(--st-landed)"
                : "var(--sev-warn)"
              : "var(--ink-faint)";
            return (
              <g
                key={node.id}
                data-node={node.id}
                transform={`translate(${pos.x} ${pos.y})`}
                className="dag-node"
                style={{ "--tone": tone } as CSSProperties}
                opacity={dimmed ? 0.5 : 1}
                onClick={() => onSelect(node.id)}
                role="button"
                aria-label={`${node.title} (${node.id}), status ${status}`}
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelect(node.id);
                  }
                }}
              >
                {selected && (
                  <rect
                    x={-4}
                    y={-4}
                    width={NODE_W + 8}
                    height={NODE_H + 8}
                    rx={12}
                    fill="none"
                    style={{ stroke: tone, strokeWidth: 1 }}
                    opacity={0.35}
                  />
                )}
                <rect
                  className="dag-node__box"
                  width={NODE_W}
                  height={NODE_H}
                  rx={9}
                  style={{
                    fill: "var(--panel-2)",
                    stroke: tone,
                    strokeWidth: selected ? 2.4 : 1.2,
                  }}
                />
                {/* status strip (the flight-strip tab) */}
                <rect x={0} y={0} width={5} height={NODE_H} rx={2.5} style={{ fill: tone }} />
                <text x={15} y={24} className="dag-node__title">
                  {truncate(node.title, 24)}
                </text>
                <text x={15} y={42} className="dag-node__id">
                  {node.id}
                </text>
                <text x={15} y={58} className="dag-node__loc">
                  {`≈ ${node.est_loc} LOC`}
                </text>
                {/* status LED */}
                <circle
                  cx={NODE_W - 16}
                  cy={16}
                  r={8}
                  fill="none"
                  style={{ stroke: tone }}
                  opacity={0.35}
                />
                <circle cx={NODE_W - 16} cy={16} r={4.5} style={{ fill: tone }}>
                  {status === "dispatched" && (
                    <animate
                      attributeName="opacity"
                      values="1;0.3;1"
                      dur="1.4s"
                      repeatCount="indefinite"
                    />
                  )}
                </circle>
                {/* review glyph */}
                <text
                  x={NODE_W - 15}
                  y={NODE_H - 12}
                  className="dag-node__glyph"
                  style={{ fill: glyphColor }}
                >
                  {reviewGlyph(state)}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
