import unittest
from unittest import mock

from scrapers import judge, second_opinion, supabase_rest
from scrapers.second_opinion import needs_opinion, report, run

LINKS = [["https://www.starbucks.com/rewards", "Starbucks Rewards"]]
GOOD = {
    "qualifies": True, "rejection_reason": "none", "confidence": "high", "is_food": True,
    "merchant": "Starbucks", "title": "Free Coffee", "description": "Free coffee with the app.",
    "brand_link_index": 0, "requires_account": True, "requires_credit_card": False,
    "starts_on": "2026-10-06", "ends_on": "2026-10-06", "usage": {"input_tokens": 3000, "output_tokens": 800},
}
CONTEST = {**GOOD, "qualifies": False, "rejection_reason": "contest"}


def candidate(decision="publish", *, judge_input=True, opinion=None, title="FREE Starbucks Coffee"):
    return {
        "id": "c1",
        "title": title,
        "source_url": "https://blog.example/free-coffee",
        "published_at": "2026-10-05T12:00:00+00:00",
        "ai_verdict": {**GOOD, "decision": decision},
        "ai_judged_at": "2026-10-05T13:00:00+00:00",
        "judge_input": {"article_text": "Free coffee today.", "links": LINKS} if judge_input else None,
        "second_opinion": opinion,
    }


class NeedsOpinionTest(unittest.TestCase):
    def test_skips_leads_this_model_already_judged(self):
        self.assertTrue(needs_opinion(candidate(), "claude-opus-5-5", redo=False))
        already = candidate(opinion={"model": "claude-opus-5-5", "decision": "publish"})
        self.assertFalse(needs_opinion(already, "claude-opus-5-5", redo=False))
        self.assertTrue(needs_opinion(already, "claude-sonnet-5-5", redo=False))
        self.assertTrue(needs_opinion(already, "claude-opus-5-5", redo=True))


class RunTest(unittest.TestCase):
    def test_stores_the_call_in_the_production_shape(self):
        with mock.patch.object(judge, "call_judge", return_value=CONTEST) as call, \
             mock.patch.object(supabase_rest, "patch_rows") as patch:
            done, tokens, unavailable, errors = run([candidate()], "claude-opus-5-5")
        self.assertEqual(call.call_args.args[1], "claude-opus-5-5")
        path, body = patch.call_args.args
        self.assertEqual(path, "deal_candidates?id=eq.c1")
        opinion = body["second_opinion"]
        self.assertEqual((opinion["decision"], opinion["model"]), ("ai: contest", "claude-opus-5-5"))
        self.assertEqual(opinion["brand_url"], "https://www.starbucks.com/rewards")
        self.assertEqual((len(done), tokens["input_tokens"], unavailable, errors), (1, 3000, 0, []))

    def test_replays_at_the_original_time(self):
        # GOOD's dates (Oct 6) are long past, but the lead was judged on Oct 5.
        with mock.patch.object(judge, "call_judge", return_value=GOOD), \
             mock.patch.object(supabase_rest, "patch_rows") as patch:
            run([candidate()], "claude-opus-5-5")
        self.assertEqual(patch.call_args.args[1]["second_opinion"]["decision"], "publish")

    def test_skips_missing_posts_and_stops_when_nothing_works(self):
        with mock.patch.object(second_opinion, "stored_or_refetched_input", return_value=None), \
             mock.patch.object(supabase_rest, "patch_rows") as patch:
            done, _, unavailable, _ = run([candidate(judge_input=False)], "claude-opus-5-5")
        patch.assert_not_called()
        self.assertEqual((done, unavailable), ([], 1))

        with mock.patch.object(judge, "call_judge", side_effect=RuntimeError("bad key")) as call, \
             mock.patch.object(supabase_rest, "patch_rows"):
            done, _, _, errors = run([candidate()] * 10, "claude-opus-5-5")
        self.assertEqual((done, call.call_count, len(errors)), ([], second_opinion.GIVE_UP_AFTER, 3))


class ReportTest(unittest.TestCase):
    def test_lists_only_the_disagreements(self):
        agree = (candidate(title="Agreed coffee"), {**GOOD, "decision": "publish"})
        disagree = (candidate(title="Disputed coffee"), {**CONTEST, "decision": "ai: contest"})
        text = report([agree, disagree], {"input_tokens": 6000, "output_tokens": 1600}, "claude-opus-5-5", 1, [])
        self.assertIn("Judged 2 leads; 1 disagree", text)
        self.assertIn("- Disputed coffee: production publish, claude-opus-5-5 reject (ai: contest)", text)
        self.assertNotIn("Agreed coffee", text)
        self.assertIn("$0.0560", text)  # 6000 × $4 + 1600 × $20 per million
        self.assertIn("1 posts unavailable", text)


if __name__ == "__main__":
    unittest.main()
