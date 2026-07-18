/**
 * Typed fetch wrappers for every cockpit endpoint. Every call throws an
 * {@link ApiError} on a non-2xx response, surfacing the FastAPI `detail`
 * and — critically — the machine-readable `reasons: string[]` a 409 gate
 * refusal carries. The server remains the authority on the approve gate.
 */
import type {
  Attribution,
  LedgerDefect,
  ReviewDecision,
  RunRecord,
  RunSummary,
  TaskDAG,
} from "./types";

const BASE = "/api";

export class ApiError extends Error {
  readonly status: number;
  /** Gate-refusal reasons (from a 409 `detail.reasons`), if any. */
  readonly reasons: string[];
  readonly detail: unknown;

  constructor(status: number, message: string, reasons: string[], detail: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.reasons = reasons;
    this.detail = detail;
  }
}

function extractReasons(detail: unknown): string[] {
  if (detail && typeof detail === "object" && "reasons" in detail) {
    const r = (detail as { reasons: unknown }).reasons;
    if (Array.isArray(r)) return r.map((x) => String(x));
  }
  return [];
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object") {
    const d = detail as Record<string, unknown>;
    if (typeof d.message === "string") return d.message;
    const reasons = extractReasons(detail);
    if (reasons.length) return reasons.join("; ");
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      headers: init?.body ? { "content-type": "application/json" } : undefined,
      ...init,
    });
  } catch (cause) {
    // Network failure / backend down.
    throw new ApiError(
      0,
      "Cannot reach the cockpit backend. Is it running on :8788?",
      [],
      cause,
    );
  }

  const text = await res.text();
  let body: unknown = undefined;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!res.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail: unknown }).detail
        : body;
    throw new ApiError(
      res.status,
      messageFrom(detail, `${res.status} ${res.statusText}`),
      extractReasons(detail),
      detail,
    );
  }

  return body as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/* ---- Endpoints ------------------------------------------------- */

export function getHealth(): Promise<{ ok: boolean }> {
  return request("/health");
}

export function listRuns(): Promise<RunSummary[]> {
  return request("/runs");
}

export function getRun(id: string): Promise<RunRecord> {
  return request(`/runs/${id}`);
}

export function createRun(body: {
  goal: string;
  repo: string;
  dag?: TaskDAG | string;
  recorded_defects?: LedgerDefect[];
  validate?: boolean;
}): Promise<RunRecord> {
  return post("/runs", body);
}

export function attachDag(id: string, dag: TaskDAG | string): Promise<RunRecord> {
  return post(`/runs/${id}/dag`, { dag });
}

export function validate(id: string): Promise<RunRecord> {
  return post(`/runs/${id}/validate`);
}

export function reviewNode(
  id: string,
  nodeId: string,
  body: { decision: ReviewDecision; note?: string },
): Promise<RunRecord> {
  return post(`/runs/${id}/nodes/${nodeId}/review`, body);
}

export function approvePlan(id: string, body?: { note?: string }): Promise<RunRecord> {
  return post(`/runs/${id}/approve`, body ?? {});
}

export function requestChanges(id: string, body: { note: string }): Promise<RunRecord> {
  return post(`/runs/${id}/request-changes`, body);
}

export function dispatch(
  id: string,
): Promise<{ run: RunRecord; prompts: Record<string, string> }> {
  return post(`/runs/${id}/dispatch`);
}

export function recordResult(
  id: string,
  nodeId: string,
  body: { passed: boolean; tail: string },
): Promise<RunRecord> {
  return post(`/runs/${id}/nodes/${nodeId}/result`, body);
}

export function recordIntegration(
  id: string,
  body: { passed: boolean; tail: string },
): Promise<RunRecord> {
  return post(`/runs/${id}/integration`, body);
}

export function setAttribution(
  id: string,
  index: number,
  body: { attribution: Attribution },
): Promise<RunRecord> {
  return post(`/runs/${id}/defects/${index}/attribution`, body);
}

/** URL for the SSE stream (consumed by an EventSource in useRun). */
export function streamUrl(id: string): string {
  return `${BASE}/runs/${id}/stream`;
}
