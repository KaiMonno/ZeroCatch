import Link from "next/link";
import { Suspense } from "react";
import { requireAdmin } from "@/lib/admin-session";
import { type JudgeLabel, type SecondOpinion, disagrees, ratio, tallyLabels } from "@/lib/judge-audit";
import { getSupabaseAdmin } from "@/lib/supabase-admin";
import type { AiVerdict } from "@/lib/types";
import { AdminNav } from "../admin-nav";
import { JudgedLeadCard } from "./judged-lead-card";

export interface JudgedLead {
  id: string;
  title: string;
  source: string;
  source_url: string;
  ai_verdict: AiVerdict;
  ai_judged_at: string | null;
  second_opinion: SecondOpinion | null;
  label: JudgeLabel | null;
}

const VIEWS = [
  { key: "todo", label: "To label" },
  { key: "published", label: "Published" },
  { key: "disagree", label: "Disagreements" },
  { key: "labeled", label: "Labeled" },
  { key: "all", label: "All" },
] as const;

export default function JudgeAuditPage({ searchParams }: PageProps<"/admin/judge">) {
  return (
    <Suspense fallback={<p className="text-sm text-muted">Loading verdicts…</p>}>
      <JudgeAudit searchParams={searchParams} />
    </Suspense>
  );
}

async function JudgeAudit({ searchParams }: Pick<PageProps<"/admin/judge">, "searchParams">) {
  await requireAdmin();
  const { show } = await searchParams;
  const view = VIEWS.find((v) => v.key === show) ?? VIEWS[0];

  const supabase = getSupabaseAdmin();
  if (!supabase) {
    return <p className="text-sm text-muted">Connect Supabase (URL + service role key) to audit the judge.</p>;
  }

  const { data, error } = await supabase
    .from("deal_candidates")
    .select("id, title, source, source_url, ai_verdict, ai_judged_at, second_opinion, judge_labels(*)")
    .not("ai_verdict", "is", null)
    .order("ai_judged_at", { ascending: false })
    .limit(500);
  if (error) throw new Error(error.message);

  const leads: JudgedLead[] = data.map(({ judge_labels, ...row }) => ({
    ...(row as Omit<JudgedLead, "label">),
    // A one-to-one embed; normalize in case it comes back as a list.
    label: ((Array.isArray(judge_labels) ? judge_labels[0] : judge_labels) as JudgeLabel | undefined) ?? null,
  }));
  const tally = tallyLabels(leads.map((lead) => ({ verdict: lead.ai_verdict, label: lead.label })));
  const published = (lead: JudgedLead) => lead.ai_verdict.decision === "publish";
  const disputed = (lead: JudgedLead) => disagrees(lead.ai_verdict, lead.second_opinion);
  const inView = {
    todo: (lead: JudgedLead) => !lead.label,
    published,
    disagree: disputed,
    labeled: (lead: JudgedLead) => Boolean(lead.label),
    all: () => true,
  }[view.key];

  const shown = leads
    .filter(inView)
    // Unlabeled first in the Published and Disagreements views, then published verdicts:
    // a wrong one is a bad deal that went live.
    .sort((a, b) => Number(Boolean(a.label)) - Number(Boolean(b.label)) || Number(published(b)) - Number(published(a)));
  const secondOpinions = leads.filter((lead) => lead.second_opinion).length;
  const counts = {
    todo: leads.length - tally.labeled,
    published: leads.filter(published).length,
    disagree: leads.filter(disputed).length,
    labeled: tally.labeled,
    all: leads.length,
  };

  return (
    <>
      <AdminNav active="judge" />
      <div>
        <h1 className="text-xl font-bold text-fg">Judge audit</h1>
        <p className="text-sm text-muted">
          Your own call on each lead the AI judged: the ground truth <code>scrapers/eval_judge.py</code> scores it
          against. Open the post and decide before reading the judge&apos;s answer.
        </p>
        <p className="mt-1 text-sm text-muted">
          {secondOpinions === 0
            ? "No second opinions yet: run Actions → Judge second opinion to have a stronger model re-judge every lead."
            : `A stronger model re-judged ${secondOpinions} of ${leads.length} leads. Disagreements lists where it would have decided differently: label those first.`}
        </p>
      </div>

      <dl className="grid grid-cols-1 gap-2 rounded-2xl border border-line bg-surface p-4 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-muted">Published deals that should be live</dt>
          <dd className="font-semibold tabular-nums text-fg">{ratio(tally.tp, tally.tp + tally.fp)}</dd>
        </div>
        <div>
          <dt className="text-muted">Good deals it published</dt>
          <dd className="font-semibold tabular-nums text-fg">{ratio(tally.tp, tally.tp + tally.fn)}</dd>
        </div>
        <div>
          <dt className="text-muted">Labeled</dt>
          <dd className="font-semibold tabular-nums text-fg">
            {tally.labeled} of {leads.length} judged leads
          </dd>
        </div>
      </dl>

      <nav aria-label="Label filter" className="flex self-start rounded-xl border border-line bg-surface p-1 text-sm">
        {VIEWS.map((v) => (
          <Link
            key={v.key}
            href={v.key === "todo" ? "/admin/judge" : `/admin/judge?show=${v.key}`}
            aria-current={v.key === view.key ? "page" : undefined}
            className={`rounded-lg px-3 py-1 ${v.key === view.key ? "bg-fg text-bg" : "text-muted hover:text-fg"}`}
          >
            {v.label} <span className="tabular-nums opacity-70">{counts[v.key]}</span>
          </Link>
        ))}
      </nav>

      {shown.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-line px-6 py-12 text-center text-sm text-muted">
          {view.key === "todo"
            ? "Every judged lead is labeled."
            : view.key === "published"
              ? "The judge hasn't published anything yet."
              : view.key === "disagree" && secondOpinions > 0
              ? "The two models agree on every lead they both judged."
              : "Nothing here yet."}
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {shown.map((lead) => (
            <li key={lead.id}>
              <JudgedLeadCard lead={lead} />
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
