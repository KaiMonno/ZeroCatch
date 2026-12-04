import { describe, expect, it } from "vitest";
import { type JudgeLabel, type SecondOpinion, disagrees, judgeCall, judgeRejection, modelName, ratio, tallyLabels } from "./judge-audit";
import type { AiVerdict } from "./types";

const verdict = (patch: Partial<AiVerdict>): AiVerdict => ({
  qualifies: true,
  rejection_reason: "none",
  confidence: "high",
  category: "pure_freebie",
  merchant: "Starbucks",
  title: "Free coffee",
  description: "Free coffee with the app.",
  requires_account: true,
  requires_credit_card: false,
  brand_url: "https://www.starbucks.com/",
  decision: "publish",
  ...patch,
});

const label = (should_publish: boolean, patch: Partial<JudgeLabel> = {}): JudgeLabel => ({
  candidate_id: "c",
  should_publish,
  reason: should_publish ? null : "contest",
  details_ok: null,
  note: null,
  labeled_at: "2026-12-03T00:00:00Z",
  ...patch,
});

const published = verdict({});
const contest = verdict({ qualifies: false, rejection_reason: "contest", decision: "ai: contest" });
const lowConfidence = verdict({ confidence: "medium", decision: "ai: confidence medium" });

describe("judgeCall", () => {
  it("maps the run's decision to a label value", () => {
    expect(judgeCall(published)).toBe("publish");
    expect(judgeCall(contest)).toBe("contest");
  });

  it("has no call to agree with when a guardrail stopped an approval", () => {
    expect(judgeCall(lowConfidence)).toBeNull();
    expect(judgeCall(verdict({ decision: "covered by a first-party source" }))).toBeNull();
    expect(judgeRejection(lowConfidence)).toBe("confidence medium");
    expect(judgeRejection(contest)).toBe("Contest");
  });
});

describe("tallyLabels", () => {
  it("counts each kind of agreement and skips unlabeled leads", () => {
    const t = tallyLabels([
      { verdict: published, label: label(true, { details_ok: true }) },
      { verdict: published, label: label(true, { details_ok: false }) },
      { verdict: published, label: label(false) }, // a bad deal went live
      { verdict: contest, label: label(true) }, // a missed freebie
      { verdict: contest, label: label(false) },
      { verdict: lowConfidence, label: null },
    ]);
    expect(t).toEqual({ labeled: 5, tp: 2, fp: 1, fn: 1, tn: 1, detailsOk: 1, detailsChecked: 2 });
  });
});

describe("second opinion", () => {
  const second = (v: AiVerdict): SecondOpinion => ({ ...v, model: "claude-opus-5-5", judged_at: "2026-12-04T00:00:00Z" });

  it("disagrees only on publish versus reject", () => {
    expect(disagrees(published, second(contest))).toBe(true);
    expect(disagrees(contest, second(published))).toBe(true);
    expect(disagrees(contest, second(lowConfidence))).toBe(false); // both rejected, for different reasons
    expect(disagrees(published, null)).toBe(false);
  });

  it("names the model", () => {
    expect(modelName("claude-opus-5-5")).toBe("Opus 5.5");
    expect(modelName("something-else")).toBe("something-else");
  });
});

describe("ratio", () => {
  it("shows counts with the percentage", () => {
    expect(ratio(17, 18)).toBe("17 of 18 (94%)");
    expect(ratio(0, 0)).toBe("none yet");
  });
});
