"""Score the AI judge against the admin's labels (recorded on /admin/judge).

    python -m scrapers.eval_judge                    # production verdicts vs. labels (free, no AI calls)
    python -m scrapers.eval_judge --rerun            # also re-run the judge on the same inputs (costs money)
    python -m scrapers.eval_judge --rerun --model claude-haiku-5-5

Every lead gets one decision, publish or reject, compared with the label:
- publish precision: of the leads the judge publishes, how many should be
  published. This is the costly mistake: a bad deal goes live.
- publish recall: of the leads that should be published, how many the judge
  published. A miss is a freebie nobody sees.
- reason agreement: when both reject, how often the reason codes match.
- details right: for correct publishes you checked, whether the title, terms,
  dates and link were right (production verdicts only).

Counts come with a 95% Wilson interval: with well under 100 labels, the
interval says more than the percentage does.

A re-run uses the input stored with the lead (judge_input). Leads judged
before that column existed are re-fetched from the blog post (robots.txt
honored); a post that's gone is skipped and counted. Each lead is replayed at
the time it was first judged, so its dates aren't "already ended" today.
"""

import argparse
import math
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import judge, supabase_rest
from .blogs import judge_links
from .classify import MERCHANTS, classify
from .fetch import fetch
from .links import article_text

# USD per million tokens (input, output), first-party API rates.
PRICES = {
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

LABELS_QUERY = (
    "judge_labels?select=should_publish,reason,details_ok,"
    "candidate:deal_candidates(id,title,source_url,published_at,ai_verdict,ai_model,ai_judged_at,judge_input,second_opinion)"
    "&order=labeled_at"
)


@dataclass
class Outcome:
    title: str
    should_publish: bool
    label_reason: str | None
    published: bool
    reason: str | None  # the judge's reason code when it rejected for a rule
    details_ok: bool | None = None


@dataclass
class Score:
    n: int = 0
    tp: int = 0  # published, should publish
    fp: int = 0  # published, should not
    fn: int = 0  # rejected, should publish
    tn: int = 0  # rejected, should not
    reason_match: int = 0
    reason_compared: int = 0
    details_ok: int = 0
    details_checked: int = 0
    misses: list[Outcome] = field(default_factory=list)


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion; (0, 1) when there's no data."""
    if total == 0:
        return 0.0, 1.0
    p = successes / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    denom = 1 + z * z / total
    return max(0.0, (centre - margin) / denom), min(1.0, (centre + margin) / denom)


def score(outcomes: list[Outcome]) -> Score:
    s = Score(n=len(outcomes))
    for o in outcomes:
        if o.published and o.should_publish:
            s.tp += 1
            if o.details_ok is not None:
                s.details_checked += 1
                s.details_ok += o.details_ok
        elif o.published:
            s.fp += 1
        elif o.should_publish:
            s.fn += 1
        else:
            s.tn += 1
            if o.reason and o.label_reason:
                s.reason_compared += 1
                s.reason_match += o.reason == o.label_reason
        if o.published != o.should_publish:
            s.misses.append(o)
    return s


def _rate(k: int, n: int) -> str:
    if n == 0:
        return "n/a (no cases yet)"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} (95% CI {lo:.0%}–{hi:.0%})"


def format_report(title: str, s: Score, cost_line: str | None = None) -> str:
    lines = [
        f"### {title}",
        "",
        f"{s.n} labeled leads. Published {s.tp + s.fp}, rejected {s.fn + s.tn}.",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Publish precision (published deals that should be live) | {_rate(s.tp, s.tp + s.fp)} |",
        f"| Publish recall (good deals that got published) | {_rate(s.tp, s.tp + s.fn)} |",
        f"| Overall agreement | {_rate(s.tp + s.tn, s.n)} |",
        f"| Reason agreement (both rejected, for a rule) | {_rate(s.reason_match, s.reason_compared)} |",
    ]
    if s.details_checked:
        lines.append(f"| Details right (title, terms, dates, link) | {_rate(s.details_ok, s.details_checked)} |")
    if cost_line:
        lines.append(f"| Cost | {cost_line} |")
    if s.misses:
        lines += ["", "Disagreements:"]
        for o in s.misses:
            judge_call = "published" if o.published else f"rejected ({o.reason or 'guardrail'})"
            truth = "should publish" if o.should_publish else f"should reject ({o.label_reason})"
            lines.append(f"- {o.title[:90]}: judge {judge_call}, label {truth}")
    return "\n".join(lines)


def _rule_reason(verdict: dict) -> str | None:
    """The judge's rule code when the model itself rejected (not a guardrail)."""
    if verdict.get("qualifies"):
        return None
    reason = verdict.get("rejection_reason")
    return reason if reason and reason != "none" else None


def production_outcome(label: dict) -> Outcome | None:
    """What the nightly run actually decided for a labeled lead."""
    candidate = label["candidate"]
    verdict = candidate.get("ai_verdict")
    if not verdict:
        return None  # labeled, but never judged (e.g. a calendar lead)
    return Outcome(
        title=candidate["title"],
        should_publish=label["should_publish"],
        label_reason=label["reason"],
        published=verdict.get("decision") == "publish",
        reason=_rule_reason(verdict),
        details_ok=label.get("details_ok"),
    )


def second_opinion_outcome(label: dict) -> Outcome | None:
    """The stronger model's stored call (scrapers/second_opinion.py), scored the same way."""
    verdict = label["candidate"].get("second_opinion")
    if not verdict:
        return None
    return Outcome(
        title=label["candidate"]["title"],
        should_publish=label["should_publish"],
        label_reason=label["reason"],
        published=verdict.get("decision") == "publish",
        reason=_rule_reason(verdict),
    )


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def replay_time(candidate: dict) -> datetime:
    """When a re-judged lead is decided for: the moment it was first judged."""
    return (
        _parse_time(candidate.get("ai_judged_at"))
        or _parse_time(candidate.get("published_at"))
        or datetime.now(timezone.utc)
    )


def stored_or_refetched_input(candidate: dict) -> tuple[str, list[tuple[str, str]]] | None:
    """(article text, links) the judge saw, or a fresh copy of the post."""
    if stored := candidate.get("judge_input"):
        return stored["article_text"], [tuple(link) for link in stored["links"]]
    try:
        page = fetch(candidate["source_url"]).decode("utf-8", "replace")
    except Exception:
        return None
    title = candidate["title"]
    merchant = classify(title, "", [], frozenset()).suggested_merchant
    blog_host = urlsplit(candidate["source_url"]).netloc.lower().removeprefix("www.")
    links = judge_links(page, blog_host, title, MERCHANTS[merchant][1] if merchant else None)
    return article_text(page)[: judge.MAX_ARTICLE_CHARS], links


def rerun_outcomes(labels: list[dict], model: str) -> tuple[list[Outcome], dict[str, int], int]:
    """Re-judge each labeled lead. Returns (outcomes, token totals, unavailable count)."""
    outcomes, tokens, unavailable = [], {"input_tokens": 0, "output_tokens": 0}, 0
    for label in labels:
        candidate = label["candidate"]
        given = stored_or_refetched_input(candidate)
        if given is None:
            unavailable += 1
            continue
        text, links = given
        lead = {"title": candidate["title"], "published_at": candidate.get("published_at")}
        verdict, deal, _ = judge.judge_lead(lead, text, links, model=model, now=replay_time(candidate))
        for key in tokens:
            tokens[key] += verdict.get("usage", {}).get(key, 0)
        outcomes.append(
            Outcome(
                title=candidate["title"],
                should_publish=label["should_publish"],
                label_reason=label["reason"],
                published=deal is not None,
                reason=_rule_reason(verdict),
            )
        )
    return outcomes, tokens, unavailable


def cost_line(tokens: dict[str, int], model: str, leads: int) -> str:
    text = f"{tokens['input_tokens']:,} input + {tokens['output_tokens']:,} output tokens"
    if model in PRICES and leads:
        price_in, price_out = PRICES[model]
        usd = (tokens["input_tokens"] * price_in + tokens["output_tokens"] * price_out) / 1_000_000
        text += f" = ${usd:.4f} (${usd / leads:.5f} per lead)"
    return text


def stored_tokens(labels: list[dict]) -> tuple[dict[str, int], int]:
    """Token totals recorded on production verdicts (only verdicts since usage logging began)."""
    tokens, counted = {"input_tokens": 0, "output_tokens": 0}, 0
    for label in labels:
        usage = (label["candidate"].get("ai_verdict") or {}).get("usage")
        if usage:
            counted += 1
            for key in tokens:
                tokens[key] += usage.get(key, 0)
    return tokens, counted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rerun", action="store_true", help="re-run the judge on the labeled leads (costs money)")
    parser.add_argument("--model", default=judge.MODEL, help=f"model for --rerun (default {judge.MODEL})")
    args = parser.parse_args()

    labels = supabase_rest.get_rows(LABELS_QUERY)
    if not labels:
        print("No labels yet. Label judged leads at /admin/judge first.")
        return 0

    production = [o for o in map(production_outcome, labels) if o]
    tokens, counted = stored_tokens(labels)
    model = labels[0]["candidate"].get("ai_model") or judge.MODEL
    reports = [
        format_report(
            "Production verdicts (what actually went live)",
            score(production),
            cost_line(tokens, model, counted) + f", from {counted} verdicts with usage logged" if counted else None,
        )
    ]

    if second := [o for o in map(second_opinion_outcome, labels) if o]:
        models = sorted({label["candidate"]["second_opinion"].get("model", "?") for label in labels if label["candidate"].get("second_opinion")})
        reports.append(format_report(f"Second opinion ({', '.join(models)}, stored)", score(second)))

    if args.rerun:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("--rerun needs ANTHROPIC_API_KEY.", file=sys.stderr)
            return 1
        outcomes, rerun_tokens, unavailable = rerun_outcomes(labels, args.model)
        note = f"{unavailable} posts unavailable and skipped" if unavailable else None
        report = format_report(
            f"Re-run on {args.model} (current prompt and guardrails)",
            score(outcomes),
            cost_line(rerun_tokens, args.model, len(outcomes)),
        )
        reports.append(report + (f"\n\n{note}." if note else ""))

    text = "\n\n".join(reports)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
