/**
 * Loads one run and keeps it live: subscribes to the SSE stream and falls
 * back to 3s polling if EventSource is unavailable or errors. Exposes the
 * current run plus `refresh` (re-fetch) and `mutate` (apply a RunRecord the
 * caller just received from a mutating endpoint, so the UI updates without a
 * round-trip). All orchestration lives here and in the views.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import * as client from "./client";
import { ApiError } from "./client";
import type { RunRecord } from "./types";

const POLL_MS = 3000;

export interface UseRun {
  run: RunRecord | null;
  error: string | null;
  loading: boolean;
  /** Force a re-fetch from the server. */
  refresh: () => Promise<void>;
  /** Apply a RunRecord returned by a mutating call (optimistic update). */
  mutate: (next: RunRecord) => void;
}

export function useRun(id: string | undefined): UseRun {
  const [run, setRun] = useState<RunRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(id));
  // Latest run id we care about, so late responses don't clobber a newer view.
  const activeId = useRef<string | undefined>(id);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const next = await client.getRun(id);
      if (activeId.current === id) {
        setRun(next);
        setError(null);
      }
    } catch (e) {
      if (activeId.current === id) {
        setError(e instanceof ApiError ? e.message : String(e));
      }
    } finally {
      if (activeId.current === id) setLoading(false);
    }
  }, [id]);

  const mutate = useCallback((next: RunRecord) => {
    setRun(next);
    setError(null);
  }, []);

  useEffect(() => {
    activeId.current = id;
    if (!id) {
      setRun(null);
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);

    let stopped = false;
    let source: EventSource | null = null;
    let pollTimer: ReturnType<typeof setInterval> | undefined;

    const poll = () => {
      if (pollTimer !== undefined || stopped) return;
      pollTimer = setInterval(() => {
        void load();
      }, POLL_MS);
    };

    // Initial fetch so the view paints immediately.
    void load();

    if (typeof EventSource !== "undefined") {
      try {
        source = new EventSource(client.streamUrl(id));
        source.addEventListener("run", (ev) => {
          if (stopped) return;
          try {
            const next = JSON.parse((ev as MessageEvent).data) as RunRecord;
            if (activeId.current === id) {
              setRun(next);
              setError(null);
              setLoading(false);
            }
          } catch {
            /* ignore malformed frame */
          }
        });
        source.onerror = () => {
          // Stream dropped — degrade to polling, don't surface a scary error.
          if (source) {
            source.close();
            source = null;
          }
          poll();
        };
      } catch {
        poll();
      }
    } else {
      poll();
    }

    return () => {
      stopped = true;
      if (source) source.close();
      if (pollTimer !== undefined) clearInterval(pollTimer);
    };
  }, [id, load]);

  return { run, error, loading, refresh: load, mutate };
}
