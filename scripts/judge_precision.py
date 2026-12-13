"""Read-only: how often does a human agree with the AI judge's approvals?

    SUPABASE_URL=… SUPABASE_SERVICE_ROLE_KEY=… python3 scripts/judge_precision.py [--out docs/judge-precision.md]

Precision = of the leads the judge approved, the fraction a human also
approved. Only GET requests; nothing is written to the database.

The catch this script exists to handle: `deal_candidates.status` is not
always a human decision. In publish mode (production since Oct 13, 2026) the
nightly run sets it itself: an approval goes through approve_candidate in the
same run, and a rejection is stored with review_note = the judge's reason
("ai: contest"). Housekeeping rejects stale leads ("auto: …"). Counting those
as human reviews would score the judge against itself. So every judged lead
is sorted by who made its final call:

- human review: approved or rejected in /admin/review (no automatic note,
  and for approvals, not in the same run as the verdict)
- judge: the nightly run acted on the verdict itself
- housekeeping: auto-rejected as stale or past its date
- undecided: still pending

Three human signals are reported, strongest first:
1. judge_labels: the admin's own call recorded on /admin/judge
2. /admin/review decisions on leads the judge had approved (shadow mode)
3. after-the-fact overrides: a deal the judge published that the admin
   later deleted (before Jan 11, 2027 nothing else deletes blog deals:
   housekeeping only removes deals that ended 90+ days ago) or that visitor
   reports hid. No override is weak evidence of agreement, not proof.
"""

import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

SAME_RUN = timedelta(hours=1)  # an approval this soon after the verdict is the run's own
CANDIDATES = (
    "deal_candidates?select=id,source,title,source_url,is_food,status,review_note,reviewed_at,"
    "deal_id,ai_verdict,ai_model,ai_judged_at,judge_labels(should_publish,reason,note)"
    "&ai_verdict=not.is.null&order=ai_judged_at"
)


def get(path: str) -> list[dict]:
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + path
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    request = urllib.request.Request(url, headers={"apikey": key, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def deals_by_id(ids: list[str]) -> dict[str, dict]:
    found = {}
    for i in range(0, len(ids), 50):
        listed = urllib.parse.quote(",".join(ids[i : i + 50]))
        for row in get(f"deals?select=id,hidden_at&id=in.({listed})"):
            found[row["id"]] = row
    return found


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    denom = 1 + z * z / n
    return max(0.0, (centre - margin) / denom), min(1.0, (centre + margin) / denom)


def rate(k: int, n: int) -> str:
    if n == 0:
        return "no data"
    lo, hi = wilson(k, n)
    return f"**{k} of {n} = {k / n:.0%}** (95% CI {lo:.0%}–{hi:.0%})"


def ai_approved(verdict: dict) -> bool:
    if "decision" in verdict:
        return verdict["decision"] == "publish"
    return bool(verdict.get("qualifies")) and verdict.get("confidence") == "high"  # oldest verdicts


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def decided_by(row: dict) -> str:
    status, note = row["status"], row.get("review_note") or ""
    if status == "pending":
        return "undecided"
    if note.startswith("auto:"):
        return "housekeeping"
    if status == "rejected" and (note == row["ai_verdict"].get("decision") or note.startswith("ai:")):
        return "judge"
    if status == "approved" and ai_approved(row["ai_verdict"]):
        judged, reviewed = _time(row.get("ai_judged_at")), _time(row.get("reviewed_at"))
        if judged and reviewed and reviewed - judged < SAME_RUN:
            return "judge"
    return "human"


def label_of(row: dict) -> dict | None:
    labels = row.get("judge_labels")
    return (labels[0] if labels else None) if isinstance(labels, list) else labels


def breakdown(rows: list[dict], key) -> str:
    counts = Counter(key(r) for r in rows)
    return ", ".join(f"{k}: {v}" for k, v in counts.most_common()) or "none"


def analyze(rows: list[dict], deals: dict[str, dict], now: datetime) -> str:
    approved = [r for r in rows if ai_approved(r["ai_verdict"])]
    out = [
        "# AI judge precision: measured",
        "",
        f"Generated {now:%Y-%m-%d %H:%M} UTC by `scripts/judge_precision.py` (read-only).",
        "",
        f"- Judged leads (stored `ai_verdict`): **{len(rows)}**; the judge approved **{len(approved)}**.",
        f"- Final status set by: {breakdown(rows, decided_by)}.",
        f"- Models: {breakdown(rows, lambda r: r.get('ai_model') or 'unknown')}.",
        "",
        "`status` alone can't measure precision: for leads the nightly run decided itself it just repeats "
        "the judge's call. Only the human signals below count.",
        "",
    ]

    # 1. Labels from /admin/judge.
    labeled = [r for r in approved if label_of(r)]
    agree = [r for r in labeled if label_of(r)["should_publish"]]
    out += [
        "## 1. Admin labels (/admin/judge): the ground truth",
        "",
        f"Precision: {rate(len(agree), len(labeled))} of labeled judge approvals should have been published.",
        f"Labeled so far: {len(labeled)} of {len(approved)} approvals"
        + (f"; {len(approved) - len(labeled)} still to label." if len(labeled) < len(approved) else "."),
    ]
    if wrong := [r for r in labeled if not label_of(r)["should_publish"]]:
        out += ["", f"Disagreements by reason: {breakdown(wrong, lambda r: label_of(r)['reason'] or 'other')}."]
        out += [f"Disagreements by source: {breakdown(wrong, lambda r: r['source'])}; "
                f"food: {breakdown(wrong, lambda r: 'yes' if r['is_food'] else 'no')}.", ""]
        out += [f"- {r['title'][:90]} ({r['source']}): {label_of(r)['reason']}"
                + (f", \"{label_of(r)['note']}\"" if label_of(r).get("note") else "") for r in wrong]
    rejected_labeled = [r for r in rows if not ai_approved(r["ai_verdict"]) and label_of(r)]
    missed = [r for r in rejected_labeled if label_of(r)["should_publish"]]
    if rejected_labeled:
        out += ["", f"Recall side: of {len(rejected_labeled)} labeled rejections, {len(missed)} should have been published."]
    out.append("")

    # 2. /admin/review decisions on judge approvals (shadow mode).
    reviewed = [r for r in approved if decided_by(r) == "human"]
    kept = [r for r in reviewed if r["status"] == "approved"]
    out += ["## 2. Review-queue decisions on judge approvals", ""]
    if reviewed:
        out.append(f"Precision: {rate(len(kept), len(reviewed))} of judge approvals a human reviewed in /admin/review were approved.")
    else:
        out.append("No data: every judge approval was acted on by the nightly run itself (publish mode), so none went through the review queue.")
    if rejected := [r for r in reviewed if r["status"] == "rejected"]:
        out += [f"Disagreements by source: {breakdown(rejected, lambda r: r['source'])}.", ""]
        out += [f"- {r['title'][:90]} ({r['source']}): {r.get('review_note') or 'no note'}" for r in rejected]
    out.append("")

    # 3. Overrides after auto-publishing.
    published = [r for r in approved if decided_by(r) == "judge" and r["status"] == "approved"]
    deleted = [r for r in published if not r.get("deal_id")]
    hidden = [r for r in published if r.get("deal_id") and (deals.get(r["deal_id"]) or {}).get("hidden_at")]
    stood = len(published) - len(deleted) - len(hidden)
    out += [
        "## 3. Auto-published deals the admin or visitors later pulled",
        "",
        f"Auto-published by the judge: {len(published)}. Deleted by the admin since: {len(deleted)}. "
        f"Hidden by visitor reports: {len(hidden)}.",
        f"Not overridden: {rate(stood, len(published))}. This is an upper bound, not precision: "
        "a bad deal nobody noticed also counts as not overridden.",
    ]
    if deleted or hidden:
        out += [""] + [f"- {r['title'][:90]} ({r['source']}): {'deleted' if r in deleted else 'hidden by reports'}" for r in deleted + hidden]
    if held := [r for r in approved if r not in published]:
        out += ["", f"Approved but never published (held as a duplicate of a live link, or a failed run): {len(held)} "
                f"({breakdown(held, decided_by)})."]
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="also write the report to this file")
    args = parser.parse_args()
    if not (os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY")):
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.", file=sys.stderr)
        return 1
    rows = get(CANDIDATES)
    deals = deals_by_id([r["deal_id"] for r in rows if r.get("deal_id")])
    report = analyze(rows, deals, datetime.now(timezone.utc))
    print(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
