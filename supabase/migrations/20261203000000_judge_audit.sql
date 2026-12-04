-- ZeroCatch: measuring the AI judge.
--
-- judge_input keeps exactly what the judge was shown (article text and the
-- numbered brand links), so a verdict can be re-run later against a new
-- prompt or model with the same input, even after the blog post changes.
--
-- judge_labels is the ground truth: the admin's own call on a judged lead,
-- recorded on /admin/judge. It's stored as the right answer (publish, or
-- reject for a reason), not as "the judge was right", so the same labels can
-- score any future model.

alter table public.deal_candidates
  add column judge_input jsonb;  -- {"article_text": "...", "links": [["https://…", "anchor"], …]}

create table public.judge_labels (
  candidate_id    uuid primary key references public.deal_candidates (id) on delete cascade,
  should_publish  boolean not null,
  -- Why it should have been rejected (one of the judge's reason codes);
  -- null when it should have been published.
  reason          text check (
    (should_publish and reason is null)
    or (not should_publish and reason in (
      'requires_purchase', 'points_or_credit', 'free_shipping', 'paid_membership', 'rebate',
      'limited_quantity', 'in_store_event', 'audience_only', 'contest', 'roundup', 'not_free',
      'expired', 'unclear', 'other'
    ))
  ),
  -- For leads that should publish: were the judge's title, terms, dates and
  -- link right? Null when not checked or not applicable.
  details_ok      boolean,
  note            text check (char_length(note) <= 500),
  labeled_at      timestamptz not null default now()
);

-- No policies: only the service role (admin server actions, the eval script)
-- can read or write labels.
alter table public.judge_labels enable row level security;
