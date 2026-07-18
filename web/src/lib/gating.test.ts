import { describe, it, expect } from "vitest";
import { canApprovePlan } from "./gating";
import { makeFixtureRun, makeApprovedNodesRun } from "../test/fixtures";

describe("canApprovePlan", () => {
  it("blocks when there is no DAG", () => {
    const run = makeApprovedNodesRun();
    run.dag = null;
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    expect(gate.reasons.join(" ")).toMatch(/no plan/i);
  });

  it("blocks when validation has not run", () => {
    const run = makeApprovedNodesRun();
    run.validation = null;
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    expect(gate.reasons.join(" ")).toMatch(/validation has not run/i);
  });

  it("blocks on a fatal defect even if every node is approved", () => {
    const run = makeApprovedNodesRun();
    run.validation = {
      defects: [
        {
          check: "V8.stub_compile",
          node_id: "quality-core",
          severity: "fatal",
          message: "lib/quality/engine.ts:6 TS2391 implementation missing.",
        },
      ],
    };
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    expect(gate.reasons.join(" ")).toMatch(/fatal/i);
  });

  it("allows warn-only defects when everything else is clear", () => {
    // makeApprovedNodesRun keeps its single WARN defect from the fixture.
    const run = makeApprovedNodesRun();
    expect(run.validation?.defects.some((d) => d.severity === "warn")).toBe(true);
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(true);
    expect(gate.reasons).toEqual([]);
  });

  it("blocks when a node has not been reviewed, naming it", () => {
    const run = makeFixtureRun(); // no reviews recorded yet
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    const text = gate.reasons.join(" ");
    expect(text).toMatch(/not yet reviewed/i);
    expect(text).toContain("quality-core");
    expect(text).toContain("lint-format");
    expect(text).toContain("rule-hook-quality");
  });

  it("blocks when a node has requested changes, naming it", () => {
    const run = makeApprovedNodesRun();
    run.node_states["lint-format"].review = {
      decision: "changes_requested",
      note: "Split the formatter helpers.",
      at: "2026-07-17T09:25:00.000Z",
    };
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    const text = gate.reasons.join(" ");
    expect(text).toMatch(/requested changes/i);
    expect(text).toContain("lint-format");
  });

  it("opens the gate when every node is approved and validation is clean of fatals", () => {
    const run = makeApprovedNodesRun();
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(true);
    expect(gate.reasons).toEqual([]);
  });

  it("reports every blocking reason at once (unreviewed + no validation)", () => {
    const run = makeFixtureRun();
    run.validation = null;
    const gate = canApprovePlan(run);
    expect(gate.ok).toBe(false);
    expect(gate.reasons.length).toBeGreaterThanOrEqual(2);
    expect(gate.reasons.join(" ")).toMatch(/validation has not run/i);
    expect(gate.reasons.join(" ")).toMatch(/not yet reviewed/i);
  });
});
