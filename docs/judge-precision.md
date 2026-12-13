# AI judge precision: measured

Generated 2026-12-13 09:51 UTC by `scripts/judge_precision.py` (read-only).

- Judged leads (stored `ai_verdict`): **120**; the judge approved **26**.
- Final status set by: judge: 115, undecided: 3, housekeeping: 2.
- Models: claude-haiku-4-5: 120.

`status` alone can't measure precision: for leads the nightly run decided itself it just repeats the judge's call. Only the human signals below count.

## 1. Admin labels (/admin/judge): the ground truth

Precision: **3 of 3 = 100%** (95% CI 44%–100%) of labeled judge approvals should have been published.
Labeled so far: 3 of 26 approvals; 23 still to label.

Recall side: of 10 labeled rejections, 1 should have been published.

## 2. Review-queue decisions on judge approvals

No data: every judge approval was acted on by the nightly run itself (publish mode), so none went through the review queue.

## 3. Auto-published deals the admin or visitors later pulled

Auto-published by the judge: 21. Deleted by the admin since: 0. Hidden by visitor reports: 1.
Not overridden: **20 of 21 = 95%** (95% CI 77%–99%). This is an upper bound, not precision: a bad deal nobody noticed also counts as not overridden.

- FREE Horror Video Game – New Games Available! (freestufffinder): hidden by reports

Approved but never published (held as a duplicate of a live link, or a failed run): 5 (undecided: 3, housekeeping: 2).
