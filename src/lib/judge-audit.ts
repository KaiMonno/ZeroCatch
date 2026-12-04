import type { AiVerdict } from "./types";

/**
 * The admin's ground truth for a judged lead (/admin/judge), stored in
 * `judge_labels` and scored by `scrapers/eval_judge.py`.
 */
export interface JudgeLabel {
  candidate_id: string;
  should_publish: boolean;
  reason: JudgeReason | null;
  details_ok: boolean | null;
  note: string | null;
  labeled_at: string;
}

/** The judge's rejection codes, plus "other". Must match the check in the judge_audit migration. */
export const JUDGE_REASONS = {
  requires_purchase: "Requires a purchase",
  points_or_credit: "Points, credit or a gift card",
  free_shipping: "Only shipping is free",
  paid_membership: "Needs a paid membership",
  rebate: "Rebate or cash back",
  limited_quantity: "Limited quantity",
  in_store_event: "In-store event",
  audience_only: "One audience only",
  contest: "Contest",
  roundup: "Roundup of many deals",
  not_free: "Not free (a discount)",
  expired: "Already over",
  unclear: "Terms unclear",
  other: "Other (add a note)",
} as const;

export type JudgeReason = keyof typeof JUDGE_REASONS;
/** One decision per lead: publish, or reject for a reason. */
export type JudgeCall = "publish" | JudgeReason;

export const isJudgeReason = (value: string): value is JudgeReason => Object.hasOwn(JUDGE_REASONS, value);

/**
 * What the nightly run decided, as a label would say it. Null when a
 * guardrail rejected an approval (confidence, dates, link, first-party
 * duplicate): there's no rule code to agree with, so the admin picks one.
 */
export function judgeCall(verdict: AiVerdict): JudgeCall | null {
  if (verdict.decision === "publish") return "publish";
  if (!verdict.qualifies && isJudgeReason(verdict.rejection_reason)) return verdict.rejection_reason;
  return null;
}

/** Why the run rejected it, in words: the rule code, or the guardrail that stopped an approval. */
export function judgeRejection(verdict: AiVerdict): string {
  const call = judgeCall(verdict);
  if (call && call !== "publish") return JUDGE_REASONS[call];
  return verdict.decision.replace(/^ai: /, "");
}

/** A stronger model's call on the same lead (scrapers/second_opinion.py). */
export type SecondOpinion = AiVerdict & { model: string; judged_at: string };

/** True when the second model would have published and production didn't, or the reverse. */
export function disagrees(verdict: AiVerdict, second: SecondOpinion | null): boolean {
  return second !== null && (verdict.decision === "publish") !== (second.decision === "publish");
}

/** "claude-opus-5-5" → "Opus 5.5". */
export function modelName(model: string): string {
  const match = /^claude-([a-z]+)-(\d+)-(\d+)$/.exec(model);
  return match ? `${match[1][0].toUpperCase()}${match[1].slice(1)} ${match[2]}.${match[3]}` : model;
}

export interface JudgeTally {
  labeled: number;
  /** Published, and should have been. */
  tp: number;
  /** Published, but shouldn't have been: a bad deal went live. */
  fp: number;
  /** Rejected, but should have been published: a missed freebie. */
  fn: number;
  tn: number;
  detailsOk: number;
  detailsChecked: number;
}

/** Production verdicts against the labels; same definitions as eval_judge.py. */
export function tallyLabels(rows: { verdict: AiVerdict; label: JudgeLabel | null }[]): JudgeTally {
  const t: JudgeTally = { labeled: 0, tp: 0, fp: 0, fn: 0, tn: 0, detailsOk: 0, detailsChecked: 0 };
  for (const { verdict, label } of rows) {
    if (!label) continue;
    t.labeled += 1;
    const published = verdict.decision === "publish";
    if (published && label.should_publish) {
      t.tp += 1;
      if (label.details_ok !== null) {
        t.detailsChecked += 1;
        if (label.details_ok) t.detailsOk += 1;
      }
    } else if (published) t.fp += 1;
    else if (label.should_publish) t.fn += 1;
    else t.tn += 1;
  }
  return t;
}

/** "17 of 18 (94%)", or "none yet". */
export function ratio(k: number, n: number): string {
  return n === 0 ? "none yet" : `${k} of ${n} (${Math.round((k / n) * 100)}%)`;
}
