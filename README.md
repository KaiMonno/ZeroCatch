# ZeroCatch

[![CI](https://github.com/KaiMonno/ZeroCatch/actions/workflows/ci.yml/badge.svg)](https://github.com/KaiMonno/ZeroCatch/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Live: [zerocatch.dev](https://zerocatch.dev)**

**Good-Faith Freebies:** a deal aggregator that only lists verified, no-strings-attached offers. No affiliate links, no "free with purchase", no trials that end the moment you cancel. New deals are found, checked and published every night with no manual work, for under $15 a year.

![ZeroCatch home feed on desktop: a featured free shampoo sample ticket with a $0.00 stamp, badges and a live countdown, above the deal grid](docs/screenshots/desktop-feed.jpg)

### See it in action

| Hide a vendor | Mark claimed | Tabs, filters and search |
| :---: | :---: | :---: |
| ![Hiding all Epic Games deals with one confirm, then tapping the chip to bring them back](docs/demo-hide-vendor.gif) | ![Marking a trial claimed so it leaves the feed, showing claimed deals, then undoing](docs/demo-mark-claimed.gif) | ![Toggling the No card and No account filters, searching for Love, then switching to the Trials tab](docs/demo-tabs-search-filter.gif) |

## Features

| Pure Freebies | Instant-Cancel Trials | Grouped indie games |
| :---: | :---: | :---: |
| ![Phone view of the Pure Freebies feed](docs/screenshots/mobile-feed.jpg) | ![Trials tab sorted longest first, with Card Required and Instant-Cancel Safe badges](docs/screenshots/mobile-trials.jpg) | ![A folder collapsing 15 free itch.io games into one card](docs/screenshots/mobile-itch-folder.jpg) |
| Free with no payment method. A GOG or Steam giveaway is featured when there is one, otherwise Epic's weekly games. | Trials you can cancel on day one and keep for the full period, longest first. | Three or more itch.io giveaways fold into one card so they can't crowd the feed. |

| Hide a vendor | Hidden vendors | Deal-alert email |
| :---: | :---: | :---: |
| ![Confirm prompt: Hide all Epic Games deals?](docs/screenshots/mobile-hide-confirm.jpg) | ![Feed with an Epic Games chip: Hiding 1 deal from Epic Games](docs/screenshots/mobile-hidden.jpg) | ![Nightly digest email listing five new deals with terms and end dates](docs/screenshots/alert-email.jpg) |
| Not into a store? Hide every deal from it, signed in or not. | Hidden vendors stay out of the feed and emails; tap a chip to bring one back. | Opt-in daily or weekly digests by topic, with one-click unsubscribe. |

- **Badges on every deal:** card required or not, account required or not, instant-cancel safe, and a live countdown to the end date.
- **Filters in the URL** (`?f=no-card,ending-soon`, `?tab=trials`), so every view can be shared and is rendered on the server. (Search was removed in Nov 2026: the feed is short enough to scan.) The Trials tab has no filters: every listed trial needs a card and an account.
- **Mark claimed:** claimed deals drop out of your feed. Works as a guest (cookie) and merges into your account when you sign in with Google.
- **Report a problem:** three separate reports in a week hide a deal until it's reviewed.
- **Installable PWA that works offline:** the app opens with the deals from your last visit (both tabs are saved on install), says how old they are, and keeps countdowns honest. Claims and hides made offline go through when the connection returns.

## How it works

- **Nightly pipeline** (Python, standard library only, on GitHub Actions): official sources (Epic, Steam, GOG, itch.io), curated trial and calendar files, and freebie blogs. Every fetch honors robots.txt with an RFC 9309 parser.
- **AI judge with guardrails:** blog leads pass keyword rules, then one structured-output call to Claude Haiku 4.5. The model can only pick the deal's link from links that match the brand in the title, so it can't invent or pick an ad URL. Only high-confidence verdicts publish, after deterministic re-checks. About $5 a year at current volume.
- **Database-enforced rules** (Supabase Postgres): check constraints (a pure freebie can never require a card), a view that filters by start and end time at query time, row-level security on every user table, and column-level grants so users can't point alert emails at someone else's inbox.
- **Tested end to end:** unit tests, Playwright flows on a real local Supabase, and axe WCAG 2.2 AA scans run on every push.
- **Next.js 16 with Cache Components:** one shared, tag-invalidated cache for the deal list, with each visitor's claims and hidden vendors applied on top per request.

| Tab | URL | What qualifies |
| --- | --- | --- |
| Pure Freebies | `/` | Free with no payment method. Account or promo code at most. |
| Instant-Cancel Trials | `/?tab=trials` | Trials you can cancel on day one and still keep the full period. Sorted longest first. |

## Stack

Next.js 16 (App Router, TypeScript, Tailwind v4) on Vercel · Supabase (Postgres, Auth) · Python scrapers on GitHub Actions · Claude Haiku 4.5 · Resend · installable PWA.

## Getting started

```bash
npm install
npm run dev            # works immediately on local sample data
```

To use a real database:

1. Create a free Supabase project.
2. Run each file in `supabase/migrations/` in filename order (SQL editor or `supabase db push`).
3. `cp .env.example .env.local` and fill in the URL, anon (publishable) key, service-role (secret) key, and an admin password.
4. `npm run seed` upserts the 8 sample deals. It's idempotent because rows are keyed on `source_key`.

Sample deals in `src/data/seed-deals.ts` are illustrative. Verify each one's real terms before publishing it.

## Testing

Every push runs three suites in CI ([`ci.yml`](.github/workflows/ci.yml)):

| Suite | Command | What it covers |
| --- | --- | --- |
| Unit (Vitest) | `npm test` | Filtering and sorting rules, URL building, expiry and duration labels, guest-cookie parsing, open-redirect guard, and unsubscribe tokens signed by the Python sender verified by the site |
| Browser (Playwright) | `npm run test:e2e` | Real flows on a production build against a throwaway local Supabase: feed, tabs, filters, the itch.io folder, claims, hiding vendors, email sign-in (link on another device, one-time use, code, rate limits) with guest data merging, alert settings, unsubscribe (link and RFC 8058 one-click), and offline mode (service worker, retries on reconnect) |
| Accessibility (axe + keyboard) | part of `npm run test:e2e` | WCAG 2.2 A/AA scans of every page at phone and desktop size, including open menus and forms, plus keyboard-only navigation |
| Scrapers | `python -m unittest discover -s scrapers/tests -t .` | Sources, rules, AI-judge guardrails, robots.txt parser, alert digests |

`npm run typecheck` uses TypeScript 7 (the native compiler, installed as `@typescript/native`). The `typescript` package is an alias for TypeScript 6's compatibility build, because typescript-eslint and Next.js still import the TS 6 API; this is the [side-by-side setup](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/#running-side-by-side-with-typescript-6.0) TypeScript recommends. Lint runs on ESLint 10.

Browser tests need Docker and the local stack, and never touch production (the config refuses a non-local Supabase URL):

```bash
npx supabase start
npx playwright install chromium   # once
npm run test:e2e                  # seeds e2e:* fixture deals, builds, serves on :3100
```

## Data model

`public.deals` holds the source of truth. Constraints enforce the feed's rules:

- `pure_freebie` rows can never require a credit card.
- `free_trial` rows must have `trial_duration_days`.
- URLs must be `https://`.

`public.active_deals` is a `security_invoker` view of deals that have started and haven't expired. It is the **read contract** for every client.

Row-level security allows `SELECT` for the anon role only. Writes go through the service-role key, used by the seed script and the scrapers.

## What qualifies

The public rules are on the site at `/what-qualifies`. A deal is listed only if it's free with **no purchase of any kind**, or an instant-cancel trial, and is none of: points/credit/gift cards, free shipping or delivery, gated behind a paid membership, a rebate or cash back, limited quantity, an in-store event, for one audience only, a contest, or a roundup. The scrapers enforce these in `scrapers/classify.py` (each rejection is logged with its reason code), and the database blocks the retired `free_with_purchase` category.

## Lead pipeline: mostly hands-off

```
Vercel Cron (~midnight PT) ─▶ GitHub Actions ─▶ scrapers/ ─▶ alert emails (Resend)
  ├─ trusted: published directly ────────────────────────────────────▶ deals ─▶ site
  │    Epic · Steam (no DLC) · GOG · itch.io · trials.toml · fixed-date calendar
  ├─ judged: keyword rules ─▶ Claude Haiku 4.5 verdict ─▶ guardrails ─▶ deals
  │    Free Stuff Finder · Freebie Shark · Hip2Save · Money Saving Mom   (AI_JUDGE_MODE: off / shadow / publish)
  └─ review queue (/admin/review): variable-date calendar entries, judged leads while the judge is off
Visitors: "Report a problem" ─▶ 3 distinct reporters in 7 days hide a deal
```

| Source | Handling |
| --- | --- |
| Epic Games | Auto-published, and featured at the top of the feed when there's no GOG or Steam giveaway (restaurant and in-store freebies are only featured by hand, since many visitors can't get to one). Next week's games are inserted early with a future `starts_at`, so the feed turns over on schedule. Synced: if Epic swaps a listed game, it's unpublished (ended weeks stay). Free-to-play games are skipped (their "giveaway" is an in-game pack) |
| `scrapers/data/trials.toml` | The file is the approval: listed trials publish, removed ones unpublish |
| `scrapers/data/food_calendar.toml` | Recurring free days: food, plus National Park fee-free days, Free Comic Book Day and Museum Day. Fixed-date entries publish 21 days ahead (hidden until the day); "~" entries go to the queue to confirm the year's date |
| Steam free-to-keep | Auto-published if Steam's API says it's a full game at 100% off right now (DLC excluded); the end date comes from the store page's "free to keep before…" notice, and anything without one is unpublished the night it leaves the free list |
| GOG giveaway | Auto-published; unpublished the night the homepage banner is gone |
| itch.io sale feed | 100%-off games with an original price of at least $3.99 auto-publish, using the feed's exact `saleends` date |
| *Ruled out* | See `scrapers/sources.py` for every source tried or considered and why it isn't used |
| Free Stuff Finder, Freebie Shark, Money Saving Mom | Feeds (robots.txt and terms permit it) → rules → strict brand-link match → AI judge → auto-publish |
| Hip2Save (freebies category) | Re-enabled with the AI judge: rules → brand link → judge, which rejects its frequent "free with purchase" posts. The main feed stays off (~1% of posts qualified) |

**AI judge** (`scrapers/judge.py`): one structured-output call per *new* lead (posts are never re-judged). It returns a verdict against the inclusion rules plus cleaned-up title, description, dates and an index into the links found in the article. It can't invent a URL. Deterministic guardrails then re-check dates, categories and the no-card rule, and only `high` confidence verdicts publish. A duplicate guard skips a deal whose brand link is already live. `AI_JUDGE_MODE` is a repository variable: `shadow` (the code default) records verdicts on the queue for comparison, and `publish` acts on them. **Production runs in `publish`** (since Oct 13): each nightly log shows `AI judge (publish, …)` with a tally of approvals and rejection reasons, then an `auto-published:` line for every deal that went live. Most nights read "no new leads", since only a handful of posts pass the keyword rules and a post is never judged twice. Without an `ANTHROPIC_API_KEY` secret the judge is off. Volume, counted from the run logs: 91 verdicts from Oct 13 to Dec 1 (about 2 a night), of which 21 were approvals and 18 went live. The cost estimate is roughly $5/year on Haiku 4.5; since Dec 2026 every verdict records its token counts, so the eval reports the measured figure.

**Measuring the judge:** verdicts have never had a ground truth, so there's no accuracy figure yet. `/admin/judge` lists every judged lead with the judge's answer folded away; the admin opens the post, records their own call (publish, or reject for a reason, plus whether the title, terms, dates and link were right), and only then can compare. `python -m scrapers.eval_judge` scores the nightly verdicts against those labels: publish precision (bad deals that went live), recall (freebies missed), reason agreement and details accuracy, each as counts with a 95% Wilson interval, since there are only dozens of leads. `--rerun [--model …]` replays each labeled lead through the current prompt and guardrails, on the exact input stored with it (`judge_input`), at the time it was first judged, to compare prompts or models on the same set. Run it from Actions → Judge eval; the report lands on the run's summary page.

**Second opinion:** labeling every lead by hand doesn't scale, so `python -m scrapers.second_opinion` (Actions → Judge second opinion) re-judges each lead with a stronger model (Opus 5.5 by default) on the same input and guardrails and stores its call (`second_opinion`). `/admin/judge?show=disagree` lists only the leads where it and production differ on publish vs. reject, flagged without saying which way so the label isn't anchored. The labeling plan: every published verdict (the Published tab, `?show=published`: a wrong one went live), every disagreement, and a random sample of the rest. Agreement between two models isn't proof, so the eval scores the second opinion against the labels too.

**Reports:** every deal card has "Report a problem" (rate-limited to 5/hour per visitor, using salted IP hashes, so no IPs are stored). Three distinct reporters within a week hide the deal until an admin unhides or unpublishes it at `/admin/deals`.

- **Scrapers:** `python -m scrapers` (`--dry-run` to preview; `--dry-run --judge` also calls the AI). Robots.txt is honored on every fetch.
- **Manual workflow options:** Actions → Scrape leads → Run workflow → `judge_check` (AI verdicts on current leads; writes nothing). Actions → Judge eval scores the judge against your labels (add `rerun` to re-judge them, optionally on another model). Actions → Judge second opinion stores a stronger model's call on every judged lead (skips ones it already did; `limit` to try a few first).
- **Scheduling:** Vercel Cron (`vercel.json`, free plan: within the hour) calls `/api/cron/scrape`, which starts the scrape workflow through GitHub's API. GitHub's own `schedule` fires 5-10 hours later and acts as a second pass for posts from the US morning. Needs `CRON_SECRET` and `GITHUB_DISPATCH_TOKEN` in Vercel.
- **Housekeeping** (`run_housekeeping()`, nightly): auto-rejects leads whose date has passed and leads pending for 14 days (calendar leads, queued 21 days ahead, wait until their date is over), deletes deals expired over 90 days ago, prunes login-failure and sign-in-email records.
- **Admin auth:** single password, HMAC-signed cookie, lockout after 5 failed attempts per IP in 15 minutes.

## Project layout

```
src/app/              home feed (tabs via searchParams), account, login, auth callback, unsubscribe, what-qualifies
src/app/admin/        review queue, published deals, judge audit (labels): password login, server actions, shared deal form
src/app/api/          cron trigger for the nightly scrape, one-click unsubscribe
src/components/       DealCard, HeroCard, DealFolder, TabNav, FilterChips, claim/hide/report controls
src/lib/deals.ts      the only deal data-access module (cached Supabase query + local fallback)
src/lib/claims.ts     who's viewing: claims and hidden vendors from the account or guest cookies
supabase/migrations/  SQL migrations (run in filename order)
scrapers/             Python sources, AI judge, its eval and second opinion, alert sender, unit tests; data/*.toml curated lists
docs/screenshots/     README images
.github/workflows/    CI (typecheck, lint, build, tests), the nightly scrape, and the manual judge eval and second opinion
```

## Roadmap

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Web MVP: two tabs, badges, filters, PWA (search was built, then removed in Nov 2026) | Done |
| 1.5 | Data pipeline: scrapers, AI judge, curated trials and calendar, reports | Done (AI judge publishing) |
| 3 | Accounts, "Mark claimed", hidden vendors, deal-alert emails | Done |
| 2 | Expo mobile app on the same Supabase backend | Planned |

### Refresh schedule

GitHub Actions cron runs in UTC.

| Job | Cron (UTC) | Local time | Why |
| --- | --- | --- | --- |
| Daily refresh | `5 8 * * *` | 12:05am PST / 1:05am PDT | Picks up new deals overnight for every US time zone. Midnight Eastern would publish next-day deals at 9pm Pacific. |

Deals appear and disappear on time no matter how often scrapers run, because `active_deals` filters on `starts_at` and `expires_at` at query time. That's why Epic needs no Thursday run: next week's games are already stored with their start time. The schedule only controls how quickly brand-new deals are discovered.

### Accounts and "Mark as claimed" (built)

- **Sign in with Google** (Supabase Auth via `@supabase/ssr`): `src/proxy.ts` refreshes the session on each request, and server code checks it with `getClaims()`. `/login` starts the OAuth flow, and `/auth/callback` exchanges the code (redirects are limited to same-site paths).
- **Or sign in by email, no password:** one email (sent through Resend via Supabase's custom SMTP) carries a link and a code. The link is verified server-side with a token hash at `/auth/confirm`, so it works on any device, and it takes one tap to use, so mail scanners that open links can't burn it. The code is for the installed PWA, where tapping a link would open the browser. Requests are capped per visitor (5/hour), per address (3/hour) and site-wide (40/day), stored only as salted hashes, so the form can't flood an inbox or use up the Resend quota the alert emails share. The same template lives in `supabase/templates/sign-in.html`.
- **Claims:** "Mark claimed" on any deal hides it from that visitor's feed, and "Show N claimed" brings it back with Undo. The deal list stays one shared cache, and each visitor's claims are filtered on top of it per request.
- **Guests:** claims are kept in an httpOnly cookie (up to 80) that the server reads, so there's no flicker on first render. On sign-in they merge into the account and the cookie is cleared.
- **Database:** `deal_claims` has RLS so users can only read and change their own rows. `my_active_deals` hides the caller's claims, ready for the Expo app.

### Hidden vendors (built)

- **"Hide <vendor>"** on any deal (with a one-tap confirm) hides every deal from that merchant, e.g. all itch.io games. Hidden vendors show as chips above the feed and on `/account`; tapping a chip brings them back.
- Works like claims: guests keep up to 25 vendors in an httpOnly cookie (URI-encoded, since names can contain commas) that merges into the account on sign-in, and signed-in users keep them in `hidden_vendors` (RLS, own rows only). `my_active_deals` and alert emails both skip hidden vendors.

### Deal-alert emails (built)

- **Opt in on `/account`:** topics (Games, Food, Trials, Other freebies) and frequency (daily when something new matches, or weekly on Mondays). Only signed-in users with a verified email can subscribe. A database trigger always sets the address from the user's own account, and column-level grants stop users from writing `email` or `last_sent_at`.
- **Sending** (`python -m scrapers.alerts`, after each nightly scrape) uses Resend's batch API from `alerts@zerocatch.dev`. A deal counts as new once it's visible, claimed deals are skipped, each subscriber gets at most one email per period, and every batch carries an `Idempotency-Key`. It's capped at 90 emails a run (Resend's free tier allows 100/day).
- **Unsubscribe:** HMAC-signed links, plus RFC 8058 one-click `List-Unsubscribe` headers that mail apps POST to `/api/alerts/unsubscribe`. Links in the email go to `/unsubscribe`, which asks before acting so link scanners can't unsubscribe anyone.
- Needs `RESEND_API_KEY` (GitHub) and the same `ALERTS_SIGNING_SECRET` in GitHub and Vercel; the send step skips quietly without them.
- **Review notice for the admin:** when a night's run queues leads for `/admin/review`, one email lists them, calendar leads first with the day to confirm them by (a dated lead nobody sees in time is a missed freebie). Set the `REVIEW_NOTIFY_EMAIL` GitHub secret to turn it on; it reuses `RESEND_API_KEY`.

### Offline support (built)

- **Service worker** (`public/sw.js`, hand-written, no dependencies): feed pages are network-first with a saved fallback, stamped with when they were saved; each saved page's `/_next/static` assets are saved with it, so even never-opened pages work offline. `/` and `/?tab=trials` are saved at install. Account, sign-in, admin and API routes are never cached, and sign-out clears saved pages. Unsaved views redirect to `/offline` (a redirect, so the URL matches the page and the router doesn't try to fetch the original route).
- **Next.js `experimental.useOffline`:** detects lost connectivity and holds navigations and Server Actions (claim, hide) until it's back, then sends them once. The service worker never answers Next's RSC, action or HEAD connectivity requests, so that detection stays accurate.
- **UI:** an offline banner with the saved time; tabs and filter links switch to full page loads while offline so saved copies answer instantly; expiry labels hydrate with the server's render time, then follow the real clock (a day-old saved page shows "Expired").
- Tested in `e2e/offline.spec.ts`: cold start offline, both tabs, the unsaved-view page, an offline claim completing on reconnect, countdowns a day later, and account pages never being cached.

### Local development with Supabase

`npx supabase start` runs Postgres, Auth and the REST API in Docker and applies `supabase/migrations/`. Then:

```bash
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321 NEXT_PUBLIC_SUPABASE_ANON_KEY=<publishable key from `npx supabase status`> npm run dev
```

## Phase 2: Expo app

There is no custom API layer to rebuild. A React Native app can create a Supabase client with the same public anon key and query `active_deals` with the same filters as `src/lib/deals.ts`. RLS already keeps that key read-only. If the logic grows, the query builder in `deals.ts` can move into a shared package that both apps import.
