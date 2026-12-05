import { expect, type Page, test } from "@playwright/test";
import { admin, expectNoA11yViolations } from "./helpers";

const SOURCE = "e2e-judge";
const verdict = {
  qualifies: true,
  rejection_reason: "none",
  confidence: "high",
  is_food: true,
  merchant: "E2E Coffee",
  title: "Free E2E coffee",
  description: "Free coffee with the E2E app.",
  brand_link_index: 0,
  requires_account: true,
  requires_credit_card: false,
  starts_on: "2026-12-05",
  ends_on: "",
  brand_url: "https://e2e-coffee.example/free",
};

const PUBLISHED = "E2E judge: FREE coffee today";
const CONTEST = "E2E judge: Win FREE coffee for a year";

async function seed() {
  // Labels go with their leads (on delete cascade).
  const { error: delError } = await admin.from("deal_candidates").delete().eq("source", SOURCE);
  if (delError) throw delError;
  const lead = (key: string, title: string, aiVerdict: object, status: string, secondOpinion: object | null = null) => ({
    source: SOURCE,
    source_key: `${SOURCE}:${key}`,
    title,
    source_url: `https://blog.example/${key}`,
    status,
    ai_verdict: aiVerdict,
    ai_model: "claude-haiku-4-5",
    ai_judged_at: new Date().toISOString(),
    second_opinion: secondOpinion,
  });
  const { error } = await admin.from("deal_candidates").insert([
    // The stronger model would have rejected the one that went live.
    lead("published", PUBLISHED, { ...verdict, decision: "publish" }, "approved", {
      ...verdict,
      qualifies: false,
      rejection_reason: "requires_purchase",
      decision: "ai: requires_purchase",
      model: "claude-opus-5-5",
      judged_at: new Date().toISOString(),
    }),
    lead("contest", CONTEST, { ...verdict, qualifies: false, rejection_reason: "contest", decision: "ai: contest" }, "rejected"),
  ]);
  if (error) throw error;
}

async function labelFor(title: string) {
  const { data, error } = await admin
    .from("deal_candidates")
    .select("judge_labels(should_publish, reason, details_ok, note)")
    .eq("source_key", `${SOURCE}:${title === PUBLISHED ? "published" : "contest"}`)
    .single();
  if (error) throw error;
  const labels = data.judge_labels as unknown;
  return (Array.isArray(labels) ? labels[0] : labels) ?? null;
}

const card = (page: Page, title: string) => page.getByRole("article").filter({ hasText: title });
const tab = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "Label filter" }).getByRole("link", { name });

test.describe("judge audit", () => {
  test.beforeEach(seed);

  test("records your call without showing the judge's first", async ({ page }) => {
    await page.goto("/admin/login");
    await page.getByLabel("Password").fill("e2e-admin-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.getByRole("link", { name: "Judge audit" }).click();
    await expect(page.getByRole("heading", { name: "Judge audit" })).toBeVisible();
    await expectNoA11yViolations(page, "judge audit");

    // The judge's answer stays folded until asked for; a disagreement is flagged without saying which way.
    const published = card(page, PUBLISHED);
    await expect(published.getByText("models disagree")).toBeVisible();
    await expect(card(page, CONTEST).getByText("models disagree")).toHaveCount(0);
    await expect(published.getByText("Free coffee with the E2E app.")).toBeHidden();
    await published.getByText("Show the judge's call").click();
    await expect(published.getByText("2026-12-05 → same day")).toBeVisible();
    await expect(published.getByText("Second opinion (Opus 5.5): Rejected: Requires a purchase")).toBeVisible();

    // The Published view lists only what went live.
    await tab(page, /^Published/).click();
    await expect(card(page, PUBLISHED)).toBeVisible();
    await expect(card(page, CONTEST)).toHaveCount(0);

    // The Disagreements view lists only that lead.
    await tab(page, /^Disagreements/).click();
    await expect(card(page, PUBLISHED)).toBeVisible();
    await expect(card(page, CONTEST)).toHaveCount(0);
    await tab(page, /^To label/).click();

    // Label the published deal from scratch: it should have been rejected.
    await published.getByLabel("Your call").selectOption("requires_purchase");
    await published.getByLabel("Note").fill("needs a purchase in the fine print");
    await published.getByRole("button", { name: "Save" }).click();
    await expect.poll(() => labelFor(PUBLISHED)).toEqual({
      should_publish: false,
      reason: "requires_purchase",
      details_ok: null,
      note: "needs a purchase in the fine print",
    });

    // Agree with the judge's rejection in one click, after opening it.
    const contest = card(page, CONTEST);
    await contest.getByText("Show the judge's call").click();
    await expect(contest.getByText("Rejected: Contest")).toBeVisible();
    await contest.getByRole("button", { name: "The judge was right" }).click();
    await expect.poll(() => labelFor(CONTEST)).toMatchObject({ should_publish: false, reason: "contest" });

    // Both are labeled now, so they move to the Labeled view.
    await tab(page, /^Labeled/).click();
    await expect(card(page, PUBLISHED).getByText("Your call: Requires a purchase")).toBeVisible();
    await expect(card(page, CONTEST).getByText("Your call: Contest")).toBeVisible();

    // A label can be removed.
    await card(page, CONTEST).getByRole("button", { name: "Remove label" }).click();
    await expect.poll(() => labelFor(CONTEST)).toBeNull();
  });
});
