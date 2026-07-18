/**
 * A realistic 3-node run fixture for component tests. Modeled on the real
 * Spark-linter DAG (runs/dag_round1.json): a root engine node plus two nodes
 * that depend on it, long multi-line specs, typed interfaces, and full
 * acceptance-test code. Every builder returns a fresh deep copy so tests can
 * mutate freely.
 */
import type { RunRecord, TaskNode } from "../api/types";

const engineNode: TaskNode = {
  id: "quality-core",
  title: "Lint engine core: types + runCourseLint",
  spec: "Create the core of a deterministic course-quality lint engine in lib/quality/.\n\nFile 1: lib/quality/types.ts — pure type definitions.\nFile 2: lib/quality/engine.ts — makeIssue() and runCourseLint().\n\nrunCourseLint normalizes lesson/step order by position, dispatches each rule,\nstable-sorts issues by location, and computes errorCount/warnCount.",
  target_files: ["lib/quality/types.ts", "lib/quality/engine.ts", "lib/quality/engine.test.ts"],
  provides: [
    {
      name: "runCourseLint",
      file: "lib/quality/engine.ts",
      signature:
        "export function runCourseLint(input: CourseLintInput, rules: LintRule[]): LintReport",
      description: "Normalizes order, dispatches to rules, sorts issues, counts severities.",
    },
    {
      name: "makeIssue",
      file: "lib/quality/engine.ts",
      signature:
        "export function makeIssue(ruleId: string, severity: LintSeverity, message: string, location?: Partial<LintLocation>): LintIssue",
      description: "Issue constructor defaulting missing location fields to null.",
    },
  ],
  requires: [],
  depends_on: [],
  acceptance_tests: [
    {
      file: "lib/quality/engine.test.ts",
      code: "import { describe, it, expect } from 'vitest';\nimport { runCourseLint } from '@/lib/quality/engine';\n\ndescribe('runCourseLint', () => {\n  it('returns an empty report when no rules are given', () => {\n    const report = runCourseLint({ course: {} as any, lessons: [] }, []);\n    expect(report.issues).toEqual([]);\n  });\n});\n",
    },
  ],
  est_loc: 120,
  status: "validated",
};

const formatNode: TaskNode = {
  id: "lint-format",
  title: "Human-readable report formatter",
  spec: "Implement lib/quality/format.ts: render a LintReport as text grouped by\nlesson with a severity summary line. Course-level issues first under a\n'Course' heading, then per-lesson groups, ending with an\n'N error(s), M warning(s)' summary line.",
  target_files: ["lib/quality/format.ts", "lib/quality/format.test.ts"],
  provides: [
    {
      name: "formatLintReport",
      file: "lib/quality/format.ts",
      signature:
        "export function formatLintReport(report: LintReport, input: CourseLintInput): string",
      description: "Renders a LintReport as grouped human-readable text.",
    },
  ],
  requires: ["LintReport", "LintIssue", "CourseLintInput"],
  depends_on: ["quality-core"],
  acceptance_tests: [
    {
      file: "lib/quality/format.test.ts",
      code: "import { describe, it, expect } from 'vitest';\nimport { formatLintReport } from '@/lib/quality/format';\n\ndescribe('formatLintReport', () => {\n  it('ends with the severity summary line', () => {\n    const out = formatLintReport({ issues: [], errorCount: 0, warnCount: 0 }, { course: {} as any, lessons: [] });\n    expect(out).toContain('0 error(s), 0 warning(s)');\n  });\n});\n",
    },
  ],
  est_loc: 60,
  status: "validated",
};

const ruleNode: TaskNode = {
  id: "rule-hook-quality",
  title: "hook-quality rule module",
  spec: "Implement the 'hook-quality' lint rule at lib/quality/rules/hook-quality.ts.\nChecks hook presence, 40-240 char length, curiosity ending, and that the\nfirst step of the first lesson is not a >700-char prose wall of text.",
  target_files: [
    "lib/quality/rules/hook-quality.ts",
    "lib/quality/rules/hook-quality.test.ts",
  ],
  provides: [
    {
      name: "hookQualityRule",
      file: "lib/quality/rules/hook-quality.ts",
      signature: "export const hookQualityRule: LintRule",
      description: "The hook-quality rule.",
    },
  ],
  requires: ["LintRule", "CourseLintInput", "makeIssue"],
  depends_on: ["quality-core"],
  acceptance_tests: [
    {
      file: "lib/quality/rules/hook-quality.test.ts",
      code: "import { describe, it, expect } from 'vitest';\nimport { hookQualityRule } from '@/lib/quality/rules/hook-quality';\n\ndescribe('hookQualityRule', () => {\n  it('has the stable id', () => {\n    expect(hookQualityRule.id).toBe('hook-quality');\n  });\n});\n",
    },
  ],
  est_loc: 70,
  status: "validated",
};

/** A fresh 3-node run in `awaiting_review`: no reviews yet, one warn defect. */
export function makeFixtureRun(): RunRecord {
  const run: RunRecord = {
    id: "run_test0001",
    goal: "Add a deterministic rule-based course-quality linter (Spark linter) to inkling.",
    repo: "/home/claude/inkling",
    status: "awaiting_review",
    created_at: "2026-07-17T09:00:00.000Z",
    updated_at: "2026-07-17T09:12:00.000Z",
    dag: {
      goal: "Add a deterministic rule-based course-quality linter (Spark linter) to inkling.",
      repo: "/home/claude/inkling",
      nodes: [engineNode, formatNode, ruleNode],
      integration_tests: [],
    },
    validation: {
      defects: [
        {
          check: "V6.granularity",
          node_id: "quality-core",
          severity: "warn",
          message:
            "quality-core est_loc 120 is on the larger side; consider whether types.ts could split out.",
        },
      ],
    },
    waves: [["quality-core"], ["lint-format", "rule-hook-quality"]],
    node_states: {
      "quality-core": { status: "validated", review: null, result: null },
      "lint-format": { status: "validated", review: null, result: null },
      "rule-hook-quality": { status: "validated", review: null, result: null },
    },
    defects: [
      {
        check: "V6.granularity",
        node_id: "quality-core",
        severity: "warn",
        message:
          "quality-core est_loc 120 is on the larger side; consider whether types.ts could split out.",
        attribution: "planner",
        round: 1,
      },
    ],
    plan_review: null,
    integration: null,
    events: [
      {
        ts: "2026-07-17T09:00:00.000Z",
        type: "created",
        message: "Run created from planner DAG (3 nodes).",
        node_id: null,
      },
      {
        ts: "2026-07-17T09:12:00.000Z",
        type: "validated",
        message: "Validation passed with 0 fatal, 1 warn defect.",
        node_id: null,
      },
    ],
  };
  // Deep clone so callers/tests can mutate without cross-contamination.
  return structuredClone(run);
}

/** The same run with every node approved and the plan gate open. */
export function makeApprovedNodesRun(): RunRecord {
  const run = makeFixtureRun();
  const at = "2026-07-17T09:20:00.000Z";
  for (const id of Object.keys(run.node_states)) {
    run.node_states[id].review = { decision: "approved", note: "", at };
  }
  run.updated_at = at;
  return run;
}
