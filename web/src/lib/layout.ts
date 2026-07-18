/**
 * Pure, deterministic DAG layout for the hand-rolled SVG graph (no graph
 * libraries). O(n + e): one pass to assign columns (= wave index) and a
 * single barycenter pass to order rows within each column so edges cross
 * less. Stays usable at 50+ nodes because it does no per-node React work —
 * DagGraph just reads these coordinates.
 */
import type { TaskNode } from "../api/types";

/** Flight-strip node box geometry (shared with DagGraph). */
export const NODE_W = 200;
export const NODE_H = 68;
export const COL_GAP = 88;
export const ROW_GAP = 28;
export const MARGIN = 44;

export interface Point {
  x: number;
  y: number;
}

export interface LayoutEdge {
  from: string;
  to: string;
  points: Point[]; // [sourceAnchor, targetAnchor]
}

export interface DagLayout {
  /** Top-left corner of each node's box, keyed by node id. */
  positions: Map<string, Point>;
  edges: LayoutEdge[];
  width: number;
  height: number;
}

const COL_STEP = NODE_W + COL_GAP;
const ROW_STEP = NODE_H + ROW_GAP;

/** Longest-path layering from `depends_on`, for when the server sent no waves. */
function deriveWaves(nodes: TaskNode[]): string[][] {
  const ids = new Set(nodes.map((n) => n.id));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const level = new Map<string, number>();
  const visiting = new Set<string>();

  const levelOf = (id: string): number => {
    const cached = level.get(id);
    if (cached !== undefined) return cached;
    if (visiting.has(id)) return 0; // cycle guard — validator forbids cycles
    visiting.add(id);
    const deps = (byId.get(id)?.depends_on ?? []).filter((d) => ids.has(d));
    let max = -1;
    for (const d of deps) max = Math.max(max, levelOf(d));
    visiting.delete(id);
    const result = max + 1;
    level.set(id, result);
    return result;
  };

  let maxLevel = 0;
  for (const n of nodes) maxLevel = Math.max(maxLevel, levelOf(n.id));
  const waves: string[][] = Array.from({ length: maxLevel + 1 }, () => []);
  for (const n of nodes) waves[level.get(n.id) ?? 0].push(n.id);
  return waves;
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0
    ? (sorted[mid - 1] + sorted[mid]) / 2
    : sorted[mid];
}

export function layoutDag(
  nodes: TaskNode[],
  waves: string[][] | null,
): DagLayout {
  const byId = new Map(nodes.map((n) => [n.id, n]));

  // Columns from server waves when available, else derived. Only keep ids
  // that actually exist; sweep any un-placed nodes into a trailing column.
  const source = waves && waves.length ? waves : deriveWaves(nodes);
  const columns: string[][] = source.map((col) => col.filter((id) => byId.has(id)));
  const placed = new Set(columns.flat());
  const leftovers = nodes.filter((n) => !placed.has(n.id)).map((n) => n.id);
  if (leftovers.length) columns.push(leftovers);

  const positions = new Map<string, Point>();
  const rowOf = new Map<string, number>();

  // Single barycenter pass, left → right. A node's key is the median of its
  // already-placed predecessors' rows; a node with none keeps its slot.
  const orderedColumns = columns
    .filter((col) => col.length > 0)
    .map((col) => {
      const withKeys = col.map((id, initialIndex) => {
        const preds = (byId.get(id)?.depends_on ?? [])
          .map((d) => rowOf.get(d))
          .filter((r): r is number => r !== undefined);
        const key = preds.length ? median(preds) : initialIndex;
        return { id, key, initialIndex };
      });
      withKeys.sort((a, b) => a.key - b.key || a.initialIndex - b.initialIndex);
      withKeys.forEach((entry, row) => rowOf.set(entry.id, row));
      return withKeys.map((entry) => entry.id);
    });

  const maxRows = orderedColumns.reduce((m, col) => Math.max(m, col.length), 0);

  orderedColumns.forEach((col, colIndex) => {
    // Vertically center shorter columns against the tallest.
    const offset = ((maxRows - col.length) / 2) * ROW_STEP;
    const x = MARGIN + colIndex * COL_STEP;
    col.forEach((id, row) => {
      positions.set(id, { x, y: MARGIN + offset + row * ROW_STEP });
    });
  });

  const edges: LayoutEdge[] = [];
  for (const node of nodes) {
    const to = positions.get(node.id);
    if (!to) continue;
    for (const depId of node.depends_on) {
      const from = positions.get(depId);
      if (!from) continue;
      edges.push({
        from: depId,
        to: node.id,
        points: [
          { x: from.x + NODE_W, y: from.y + NODE_H / 2 },
          { x: to.x, y: to.y + NODE_H / 2 },
        ],
      });
    }
  }

  const cols = orderedColumns.length;
  const width = cols > 0 ? MARGIN * 2 + cols * NODE_W + (cols - 1) * COL_GAP : MARGIN * 2;
  const height =
    maxRows > 0 ? MARGIN * 2 + maxRows * NODE_H + (maxRows - 1) * ROW_GAP : MARGIN * 2;

  return { positions, edges, width, height };
}
