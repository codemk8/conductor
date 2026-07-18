import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import PlanReview from "./PlanReview";
import { makeFixtureRun, makeApprovedNodesRun } from "../test/fixtures";
import type { RunRecord } from "../api/types";

// Mock the api client module but keep the real ApiError / streamUrl so the
// 409-reasons path is exercised end to end. jsdom has no EventSource, so
// useRun degrades to polling — which calls the mocked getRun.
vi.mock("../api/client", async (importActual) => {
  const actual = await importActual<typeof import("../api/client")>();
  return {
    ...actual,
    getRun: vi.fn(),
    reviewNode: vi.fn(),
    approvePlan: vi.fn(),
    requestChanges: vi.fn(),
    setAttribution: vi.fn(),
  };
});

import * as client from "../api/client";
import { ApiError } from "../api/client";

const RUN_ID = "run_test0001";

function renderPlan() {
  return render(
    <MemoryRouter initialEntries={[`/runs/${RUN_ID}/plan`]}>
      <Routes>
        <Route path="/runs/:id/plan" element={<PlanReview />} />
      </Routes>
    </MemoryRouter>,
  );
}

function approvedRunRecord(): RunRecord {
  const run = makeApprovedNodesRun();
  run.status = "approved";
  run.plan_review = {
    decision: "approved",
    note: "",
    at: "2026-07-17T09:30:00.000Z",
  };
  return run;
}

beforeEach(() => {
  vi.mocked(client.getRun).mockReset();
  vi.mocked(client.reviewNode).mockReset();
  vi.mocked(client.approvePlan).mockReset();
  vi.mocked(client.requestChanges).mockReset();
});

describe("PlanReview approve gating", () => {
  it("disables Approve plan and shows the blocking reasons when nodes are unreviewed", async () => {
    vi.mocked(client.getRun).mockResolvedValue(makeFixtureRun());
    renderPlan();

    const approve = await screen.findByRole("button", { name: /approve plan/i });
    expect(approve).toBeDisabled();
    // Reasons list is rendered verbatim from canApprovePlan.
    expect(await screen.findByText(/not yet reviewed/i)).toBeInTheDocument();
  });

  it("records a node review via the panel and then opens the gate", async () => {
    vi.mocked(client.getRun).mockResolvedValue(makeFixtureRun());
    // The mutating call returns the fully-approved run.
    vi.mocked(client.reviewNode).mockResolvedValue(makeApprovedNodesRun());
    renderPlan();

    const approve = await screen.findByRole("button", { name: /approve plan/i });
    expect(approve).toBeDisabled();

    // The first node (quality-core) is auto-selected; approve it in the panel.
    const nodeApprove = await screen.findByRole("button", { name: /^Approve$/ });
    fireEvent.click(nodeApprove);

    expect(client.reviewNode).toHaveBeenCalledWith(RUN_ID, "quality-core", {
      decision: "approved",
      note: "",
    });

    await waitFor(() => expect(approve).toBeEnabled());
  });

  it("calls approvePlan when the enabled button is clicked", async () => {
    vi.mocked(client.getRun).mockResolvedValue(makeApprovedNodesRun());
    vi.mocked(client.approvePlan).mockResolvedValue(approvedRunRecord());
    renderPlan();

    const approve = await screen.findByRole("button", { name: /approve plan/i });
    await waitFor(() => expect(approve).toBeEnabled());

    fireEvent.click(approve);
    await waitFor(() =>
      expect(client.approvePlan).toHaveBeenCalledWith(RUN_ID, {}),
    );
  });

  it("renders the server's 409 reasons verbatim when approve is refused", async () => {
    vi.mocked(client.getRun).mockResolvedValue(makeApprovedNodesRun());
    vi.mocked(client.approvePlan).mockRejectedValue(
      new ApiError(
        409,
        "gate refused",
        ["node rule-hook-quality is not approved on the server"],
        { reasons: ["node rule-hook-quality is not approved on the server"] },
      ),
    );
    renderPlan();

    const approve = await screen.findByRole("button", { name: /approve plan/i });
    await waitFor(() => expect(approve).toBeEnabled());
    fireEvent.click(approve);

    expect(
      await screen.findByText(/not approved on the server/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/server refused/i)).toBeInTheDocument();
  });

  it("freezes the per-node review controls once the plan is approved", async () => {
    vi.mocked(client.getRun).mockResolvedValue(approvedRunRecord());
    renderPlan();

    // Scope to the node inspector: the review bar also has a "Request changes".
    const panel = await screen.findByRole("complementary", { name: /quality-core/i });
    const nodeApprove = within(panel).getByRole("button", { name: /^Approve$/ });
    expect(nodeApprove).toBeDisabled();
    const requestChanges = within(panel).getByRole("button", {
      name: /^Request changes$/,
    });
    expect(requestChanges).toBeDisabled();
  });
});
