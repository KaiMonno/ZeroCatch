-- ZeroCatch: a second opinion on the AI judge.
--
-- scrapers/second_opinion.py re-judges each judged lead with a stronger
-- model, on the same input and with the same guardrails, and stores its call
-- here. /admin/judge then lists the leads where the two disagree, so only
-- those need a careful human look.
--
-- Shape: the stronger model's verdict plus {"model", "decision", "judged_at"},
-- where decision is "publish" or the reason it wasn't (as in ai_verdict).

alter table public.deal_candidates
  add column second_opinion jsonb;
