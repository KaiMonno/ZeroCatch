import unittest
from unittest import mock

from scrapers import eval_judge, judge
from scrapers.eval_judge import (
    Outcome, cost_line, format_report, production_outcome, rerun_outcomes, score, second_opinion_outcome, wilson,
)

LINKS = [["https://www.starbucks.com/rewards", "Starbucks Rewards"]]
GOOD = {
    "qualifies": True, "rejection_reason": "none", "confidence": "high", "is_food": True,
    "merchant": "Starbucks", "title": "Free Coffee", "description": "Free coffee with the app.",
    "brand_link_index": 0, "requires_account": True, "requires_credit_card": False,
    "starts_on": "2026-10-06", "ends_on": "2026-10-06", "usage": {"input_tokens": 1000, "output_tokens": 200},
}
CONTEST = {**GOOD, "qualifies": False, "rejection_reason": "contest", "usage": {"input_tokens": 900, "output_tokens": 100}}


def label(should_publish, reason=None, *, verdict=None, decision=None, judge_input=True, details_ok=None):
    candidate = {
        "id": "c1",
        "title": "FREE Starbucks Coffee",
        "source_url": "https://blog.example/free-coffee",
        "published_at": "2026-10-05T12:00:00+00:00",
        "ai_verdict": {**verdict, "decision": decision} if verdict else None,
        "ai_model": "claude-haiku-4-5",
        "ai_judged_at": "2026-10-05T13:00:00+00:00",
        "judge_input": {"article_text": "Free coffee today.", "links": LINKS} if judge_input else None,
    }
    return {"should_publish": should_publish, "reason": reason, "details_ok": details_ok, "candidate": candidate}


def outcome(published, should_publish, reason=None, label_reason=None, details_ok=None):
    return Outcome("t", should_publish, label_reason, published, reason, details_ok)


class WilsonTest(unittest.TestCase):
    def test_known_values(self):
        lo, hi = wilson(9, 10)
        self.assertAlmostEqual(lo, 0.596, places=3)
        self.assertAlmostEqual(hi, 0.982, places=3)

    def test_edges(self):
        self.assertEqual(wilson(0, 0), (0.0, 1.0))
        lo, hi = wilson(5, 5)
        self.assertEqual(hi, 1.0)
        self.assertLess(lo, 1.0)  # five out of five is not proof of 100%


class ScoreTest(unittest.TestCase):
    def test_confusion_and_reasons(self):
        s = score([
            outcome(True, True, details_ok=True),
            outcome(True, True, details_ok=False),
            outcome(True, False, label_reason="requires_purchase"),  # a bad deal went live
            outcome(False, True),  # a missed freebie
            outcome(False, False, reason="contest", label_reason="contest"),
            outcome(False, False, reason="roundup", label_reason="contest"),
            outcome(False, False, reason=None, label_reason="unclear"),  # guardrail: no reason to compare
        ])
        self.assertEqual((s.tp, s.fp, s.fn, s.tn), (2, 1, 1, 3))
        self.assertEqual((s.reason_match, s.reason_compared), (1, 2))
        self.assertEqual((s.details_ok, s.details_checked), (1, 2))
        self.assertEqual(len(s.misses), 2)

    def test_report_names_disagreements_and_handles_no_publishes(self):
        text = format_report("Test", score([outcome(False, True)]))
        self.assertIn("Publish precision (published deals that should be live) | n/a (no cases yet)", text)
        self.assertIn("Publish recall (good deals that got published) | 0/1 = 0%", text)
        self.assertIn("judge rejected (guardrail), label should publish", text)


class ProductionOutcomeTest(unittest.TestCase):
    def test_reads_the_stored_decision(self):
        o = production_outcome(label(True, verdict=GOOD, decision="publish", details_ok=True))
        self.assertEqual((o.published, o.should_publish, o.details_ok), (True, True, True))
        o = production_outcome(label(False, "contest", verdict=CONTEST, decision="ai: contest"))
        self.assertEqual((o.published, o.reason), (False, "contest"))

    def test_first_party_duplicate_counts_as_rejected(self):
        o = production_outcome(label(False, "other", verdict=GOOD, decision="covered by a first-party source"))
        self.assertFalse(o.published)
        self.assertIsNone(o.reason)  # the model approved it; a rule after the model rejected it

    def test_unjudged_leads_are_skipped(self):
        self.assertIsNone(production_outcome(label(True)))

    def test_scores_the_stored_second_opinion(self):
        labeled = label(False, "contest", verdict=GOOD, decision="publish")
        self.assertIsNone(second_opinion_outcome(labeled))
        labeled["candidate"]["second_opinion"] = {**CONTEST, "decision": "ai: contest", "model": "claude-opus-5-5"}
        o = second_opinion_outcome(labeled)
        self.assertEqual((o.published, o.reason, o.should_publish), (False, "contest", False))


class RerunTest(unittest.TestCase):
    def test_replays_stored_input_at_the_original_time(self):
        # GOOD's dates (Oct 6) are long past; replayed at the judged time they still publish.
        with mock.patch.object(judge, "call_judge", return_value=GOOD) as call:
            outcomes, tokens, unavailable = rerun_outcomes([label(True)], "claude-haiku-5-5")
        self.assertTrue(outcomes[0].published)
        self.assertEqual(tokens, {"input_tokens": 1000, "output_tokens": 200})
        self.assertEqual(unavailable, 0)
        prompt, model = call.call_args.args
        self.assertEqual(model, "claude-haiku-5-5")
        self.assertIn("[0] https://www.starbucks.com/rewards", prompt)

    def test_refetches_old_leads_and_skips_missing_posts(self):
        page = (
            b'<article><p>Free coffee today.</p><a href="https://www.starbucks.com/offer">Starbucks</a>'
            b'<a href="https://ads.example.com/x">Ad</a></article>'
        )
        with mock.patch.object(eval_judge, "fetch", return_value=page), \
             mock.patch.object(judge, "call_judge", return_value=CONTEST) as call:
            outcomes, _, unavailable = rerun_outcomes([label(False, "contest", judge_input=False)], judge.MODEL)
        prompt = call.call_args.args[0]
        self.assertIn("[0] https://www.starbucks.com/offer", prompt)
        self.assertNotIn("ads.example.com", prompt)  # only title/merchant links, as in production
        self.assertEqual((outcomes[0].published, outcomes[0].reason, unavailable), (False, "contest", 0))

        with mock.patch.object(eval_judge, "fetch", side_effect=OSError("404")), \
             mock.patch.object(judge, "call_judge") as call:
            outcomes, _, unavailable = rerun_outcomes([label(True, judge_input=False)], judge.MODEL)
        call.assert_not_called()
        self.assertEqual((outcomes, unavailable), ([], 1))


class CostTest(unittest.TestCase):
    def test_prices_known_models(self):
        tokens = {"input_tokens": 2_000_000, "output_tokens": 200_000}
        self.assertEqual(
            cost_line(tokens, "claude-haiku-4-5", 100),
            "2,000,000 input + 200,000 output tokens = $3.0000 ($0.03000 per lead)",
        )
        self.assertNotIn("$", cost_line(tokens, "some-other-model", 100))


if __name__ == "__main__":
    unittest.main()
