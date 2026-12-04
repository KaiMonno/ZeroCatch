import { Bot, ExternalLink } from "lucide-react";
import { JUDGE_REASONS, disagrees, judgeCall, judgeRejection, modelName } from "@/lib/judge-audit";
import { clearJudgeLabel, labelJudgeVerdict } from "../actions";
import type { JudgedLead } from "./page";

const field = "rounded-lg border border-line bg-bg px-2 py-1.5 text-sm text-fg";

export function JudgedLeadCard({ lead }: { lead: JudgedLead }) {
  const verdict = lead.ai_verdict;
  const call = judgeCall(verdict);
  const published = verdict.decision === "publish";
  const label = lead.label;
  const labelCall = label ? (label.should_publish ? "publish" : label.reason) : null;
  const second = lead.second_opinion;

  return (
    <article className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span className="rounded-md bg-white/5 px-1.5 py-0.5 font-medium uppercase tracking-wide">{lead.source}</span>
        {lead.ai_judged_at && <span>judged {lead.ai_judged_at.slice(0, 10)}</span>}
        {/* Says that they differ, not how, so it doesn't anchor your call. */}
        {disagrees(verdict, second) && (
          <span className="rounded-md bg-amber-400/10 px-1.5 py-0.5 font-medium text-amber-300">models disagree</span>
        )}
      </div>

      <h2 className="font-semibold leading-snug text-fg">
        <a
          href={lead.source_url}
          target="_blank"
          rel="noopener noreferrer nofollow"
          className="inline-flex items-start gap-1.5 hover:underline"
        >
          {lead.title}
          <ExternalLink aria-label="(opens the blog post)" className="mt-1 size-3.5 shrink-0 text-muted" />
        </a>
      </h2>

      {/* Hidden until opened (or labeled), so your call isn't anchored on the judge's. */}
      <details open={Boolean(label)} className="rounded-xl border border-line open:bg-bg/40">
        <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-xl px-3 py-2 text-sm text-muted hover:bg-white/5 [&::-webkit-details-marker]:hidden">
          <Bot aria-hidden className="size-4" />
          Show the judge&apos;s call
        </summary>
        <div className="flex flex-col gap-2 border-t border-line p-3 text-sm">
          <p className={published ? "font-medium text-emerald-300" : "text-fg"}>
            {published ? "Published" : `Rejected: ${judgeRejection(verdict)}`}
            <span className="text-muted"> · {verdict.confidence} confidence</span>
          </p>
          {published && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-muted">
              <dt>Title</dt>
              <dd className="text-fg">{verdict.title}</dd>
              <dt>Terms</dt>
              <dd className="text-fg">{verdict.description}</dd>
              <dt>Dates</dt>
              <dd className="text-fg">
                {/* Same rules as judge.verdict_to_deal: a start alone is a one-day deal. */}
                {verdict.starts_on || "now"} →{" "}
                {verdict.ends_on || (verdict.starts_on ? "same day" : "7 days (no dates stated)")}
              </dd>
              <dt>Link</dt>
              <dd className="min-w-0 break-all">
                {verdict.brand_url ? (
                  <a href={verdict.brand_url} target="_blank" rel="noopener noreferrer nofollow" className="text-fg underline">
                    {verdict.brand_url}
                  </a>
                ) : (
                  "none"
                )}
              </dd>
            </dl>
          )}
          {second && (
            <p className="text-muted">
              Second opinion ({modelName(second.model)}):{" "}
              <span className={second.decision === "publish" ? "font-medium text-emerald-300" : "text-fg"}>
                {second.decision === "publish" ? "Published" : `Rejected: ${judgeRejection(second)}`}
              </span>
              {second.decision === "publish" && second.title !== verdict.title && <> · as &ldquo;{second.title}&rdquo;</>}
            </p>
          )}
          {call && !label && (
            <form action={labelJudgeVerdict}>
              <input type="hidden" name="candidate_id" value={lead.id} />
              <input type="hidden" name="call" value={call} />
              <button className="rounded-lg border border-line px-3 py-1.5 text-sm text-emerald-300 hover:bg-emerald-500/10">
                The judge was right
              </button>
            </form>
          )}
        </div>
      </details>

      {label && (
        <p className="text-sm text-fg">
          Your call: {label.should_publish ? "publish" : JUDGE_REASONS[label.reason ?? "other"]}
          {label.should_publish && label.details_ok !== null && (
            <span className="text-muted"> · details {label.details_ok ? "right" : "wrong"}</span>
          )}
          {label.note && <span className="text-muted"> · {label.note}</span>}
        </p>
      )}

      <form action={labelJudgeVerdict} className="flex flex-wrap items-center gap-2">
        <input type="hidden" name="candidate_id" value={lead.id} />
        <label htmlFor={`call-${lead.id}`} className="sr-only">
          Your call
        </label>
        <select id={`call-${lead.id}`} name="call" required defaultValue={labelCall ?? ""} className={field}>
          <option value="" disabled>
            Your call…
          </option>
          <option value="publish">Should publish</option>
          <optgroup label="Should reject">
            {Object.entries(JUDGE_REASONS).map(([value, text]) => (
              <option key={value} value={value}>
                {text}
              </option>
            ))}
          </optgroup>
        </select>
        <label htmlFor={`details-${lead.id}`} className="sr-only">
          Were the judge&apos;s title, terms, dates and link right?
        </label>
        <select
          id={`details-${lead.id}`}
          name="details"
          defaultValue={label?.details_ok === null || !label ? "" : label.details_ok ? "right" : "wrong"}
          className={field}
        >
          <option value="">Details: not checked</option>
          <option value="right">Details right</option>
          <option value="wrong">Details wrong</option>
        </select>
        <label htmlFor={`note-${lead.id}`} className="sr-only">
          Note
        </label>
        <input
          id={`note-${lead.id}`}
          name="note"
          maxLength={500}
          defaultValue={label?.note ?? ""}
          placeholder="Note (optional)"
          className={`min-w-48 flex-1 ${field} placeholder:text-muted`}
        />
        <button className="rounded-lg bg-fg px-3 py-1.5 text-sm font-medium text-bg hover:opacity-90">
          {label ? "Update" : "Save"}
        </button>
      </form>

      {label && (
        <form action={clearJudgeLabel}>
          <input type="hidden" name="candidate_id" value={lead.id} />
          <button className="text-xs text-muted underline hover:text-fg">Remove label</button>
        </form>
      )}
    </article>
  );
}
