"""Second opinion on the AI judge: re-judge every judged lead with a stronger
model and store its call, so /admin/judge can list the leads where the two
disagree. Only those need a careful human look.

    python -m scrapers.second_opinion                  # Opus 5.5, leads it hasn't judged yet
    python -m scrapers.second_opinion --limit 10       # try a few first
    python -m scrapers.second_opinion --model claude-sonnet-5-5
    python -m scrapers.second_opinion --redo           # re-judge leads that already have one

Same prompt, same input (judge_input, or the post re-fetched for older leads)
and the same guardrails as production, replayed at the time the lead was
first judged. Two models agreeing doesn't prove either is right, so
eval_judge.py still scores both against your labels.
"""

import argparse
import os
import sys
from datetime import datetime, timezone

from . import judge, supabase_rest
from .eval_judge import cost_line, replay_time, stored_or_refetched_input

DEFAULT_MODEL = "claude-opus-5-5"
QUERY = (
    "deal_candidates?select=id,title,source_url,published_at,ai_verdict,ai_judged_at,judge_input,second_opinion"
    "&ai_verdict=not.is.null&order=ai_judged_at.desc"
)
GIVE_UP_AFTER = 3  # errors in a row with nothing done: a bad key or model name, not a bad lead


def published(verdict: dict | None) -> bool:
    return (verdict or {}).get("decision") == "publish"


def call(verdict: dict) -> str:
    return "publish" if published(verdict) else f"reject ({verdict.get('decision', '?')})"


def needs_opinion(candidate: dict, model: str, redo: bool) -> bool:
    return redo or (candidate.get("second_opinion") or {}).get("model") != model


def opinion_for(candidate: dict, model: str) -> dict | None:
    """The model's verdict in the same shape as ai_verdict, or None when the post is gone."""
    given = stored_or_refetched_input(candidate)
    if given is None:
        return None
    text, links = given
    lead = {"title": candidate["title"], "published_at": candidate.get("published_at")}
    verdict, deal, reason = judge.judge_lead(lead, text, links, model=model, now=replay_time(candidate))
    index = verdict.get("brand_link_index", -1)
    brand_url = links[index][0] if isinstance(index, int) and 0 <= index < len(links) else None
    return {
        **verdict,
        "brand_url": brand_url,
        "decision": "publish" if deal else reason,
        "model": model,
        "judged_at": datetime.now(timezone.utc).isoformat(),
    }


def run(candidates: list[dict], model: str) -> tuple[list[tuple[dict, dict]], dict[str, int], int, list[str]]:
    """Judge and store each lead. Returns ((lead, opinion) pairs, tokens, unavailable, errors)."""
    done, tokens, unavailable, errors = [], {"input_tokens": 0, "output_tokens": 0}, 0, []
    for candidate in candidates:
        try:
            opinion = opinion_for(candidate, model)
            if opinion is None:
                unavailable += 1
                continue
            supabase_rest.patch_rows(f"deal_candidates?id=eq.{candidate['id']}", {"second_opinion": opinion})
        except Exception as err:
            errors.append(f"{candidate['title'][:60]}: {err}")
            if not done and len(errors) >= GIVE_UP_AFTER:
                break
            continue
        for key in tokens:
            tokens[key] += opinion.get("usage", {}).get(key, 0)
        done.append((candidate, opinion))
    return done, tokens, unavailable, errors


def report(done: list[tuple[dict, dict]], tokens: dict[str, int], model: str, unavailable: int, errors: list[str]) -> str:
    disagree = [(c, o) for c, o in done if published(c["ai_verdict"]) != published(o)]
    lines = [
        f"### Second opinion: {model}",
        "",
        f"Judged {len(done)} leads; {len(disagree)} disagree with production on publish vs. reject.",
    ]
    if done:
        lines.append(f"Cost: {cost_line(tokens, model, len(done))}.")
    if unavailable:
        lines.append(f"{unavailable} posts unavailable and skipped.")
    if errors:
        lines += ["", f"{len(errors)} errors:"] + [f"- {e}" for e in errors[:10]]
    if disagree:
        lines += ["", "Disagreements (review these at /admin/judge?show=disagree):"]
        for c, o in disagree:
            lines.append(f"- {c['title'][:90]}: production {call(c['ai_verdict'])}, {model} {call(o)}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"the second model (default {DEFAULT_MODEL})")
    parser.add_argument("--limit", type=int, default=0, help="judge at most this many leads (0 = all)")
    parser.add_argument("--redo", action="store_true", help="also re-judge leads that already have this model's opinion")
    args = parser.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Needs ANTHROPIC_API_KEY.", file=sys.stderr)
        return 1

    candidates = [c for c in supabase_rest.get_rows(QUERY) if needs_opinion(c, args.model, args.redo)]
    if args.limit:
        candidates = candidates[: args.limit]
    done, tokens, unavailable, errors = run(candidates, args.model)

    text = report(done, tokens, args.model, unavailable, errors)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 1 if errors and not done else 0


if __name__ == "__main__":
    sys.exit(main())
