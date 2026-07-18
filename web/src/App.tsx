/**
 * App shell + router. Top bar carries the brand, a run selector, and the
 * active run's title/status. The left rail switches between the three views
 * for the active run. Views own their own data (useRun); the shell only
 * needs the run list for the selector and the active summary for the header.
 */
import { useEffect, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import * as client from "./api/client";
import type { RunSummary } from "./api/types";
import StatusBadge from "./components/StatusBadge";
import { truncate } from "./lib/format";
import RunHistory from "./views/RunHistory";
import PlanReview from "./views/PlanReview";
import RunTimeline from "./views/RunTimeline";

function matchRunId(pathname: string): string | null {
  const m = pathname.match(/^\/runs\/([^/]+)/);
  return m ? m[1] : null;
}

function activeView(pathname: string): "history" | "plan" | "timeline" {
  if (pathname.endsWith("/timeline")) return "timeline";
  if (pathname.includes("/runs/")) return "plan";
  return "history";
}

function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);

  const activeRunId = matchRunId(location.pathname);
  const view = activeView(location.pathname);

  useEffect(() => {
    if (activeRunId) setCurrentRunId(activeRunId);
  }, [activeRunId]);

  // Keep the selector fresh; refetch on navigation between top-level views.
  useEffect(() => {
    let cancelled = false;
    client
      .listRuns()
      .then((data) => !cancelled && setRuns(data))
      .catch(() => !cancelled && setRuns([]));
    return () => {
      cancelled = true;
    };
  }, [location.pathname]);

  const activeSummary = runs.find((r) => r.id === activeRunId) ?? null;
  const navRunId = currentRunId ?? activeRunId;

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand__mark" aria-hidden="true">
            ◇
          </span>
          <span className="brand__name mono">CONDUCTOR</span>
          <span className="brand__sub">architect's cockpit</span>
        </Link>

        <div className="topbar__run">
          {runs.length > 0 && (
            <label className="run-select">
              <span className="run-select__label eyebrow">run</span>
              <select
                value={navRunId ?? ""}
                onChange={(e) => {
                  const value = e.target.value;
                  if (value) navigate(`/runs/${value}/plan`);
                }}
              >
                <option value="" disabled>
                  select a run…
                </option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.id} · {truncate(r.goal, 52)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {activeSummary && (
            <div className="topbar__status">
              <span className="topbar__goal" title={activeSummary.goal}>
                {truncate(activeSummary.goal, 64)}
              </span>
              <StatusBadge status={activeSummary.status} large />
            </div>
          )}
        </div>
      </header>

      <div className="shell__body">
        <nav className="railnav" aria-label="Views">
          <NavLink to="/" end className="railnav__item" data-active={view === "history"}>
            <span className="railnav__glyph" aria-hidden="true">
              ▤
            </span>
            <span className="railnav__label">Flight log</span>
          </NavLink>
          <RailLink
            to={navRunId ? `/runs/${navRunId}/plan` : null}
            active={view === "plan"}
            glyph="◈"
            label="Plan review"
          />
          <RailLink
            to={navRunId ? `/runs/${navRunId}/timeline` : null}
            active={view === "timeline"}
            glyph="≣"
            label="Timeline"
          />
        </nav>

        <main className="shell__main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function RailLink({
  to,
  active,
  glyph,
  label,
}: {
  to: string | null;
  active: boolean;
  glyph: string;
  label: string;
}) {
  if (!to) {
    return (
      <span
        className="railnav__item railnav__item--disabled"
        title="Open a run first"
        aria-disabled="true"
      >
        <span className="railnav__glyph" aria-hidden="true">
          {glyph}
        </span>
        <span className="railnav__label">{label}</span>
      </span>
    );
  }
  return (
    <NavLink to={to} className="railnav__item" data-active={active}>
      <span className="railnav__glyph" aria-hidden="true">
        {glyph}
      </span>
      <span className="railnav__label">{label}</span>
    </NavLink>
  );
}

function NotFound() {
  return (
    <div className="view">
      <div className="notice notice--empty">
        <p className="notice__title">Off the map</p>
        <p>
          That route doesn't exist. <Link to="/">Return to the flight log.</Link>
        </p>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<RunHistory />} />
        <Route path="/runs/:id/plan" element={<PlanReview />} />
        <Route path="/runs/:id/timeline" element={<RunTimeline />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
