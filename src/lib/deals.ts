import "server-only";

import { cacheLife, cacheTag } from "next/cache";
import { buildSeedDeals } from "@/data/seed-deals";
import { getSupabase } from "./supabase";
import type { FilterSlug } from "./tabs";
import type { Deal, DealCategory } from "./types";

const ENDING_SOON_MS = 3 * 86_400_000;

export interface DealQuery {
  category: DealCategory;
  filters?: FilterSlug[];
}

/**
 * Every active deal, cached for about a minute and shared by all visitors. The
 * feed is small (hundreds of rows at most), so one cached read plus in-memory
 * filtering keeps Supabase usage flat no matter how many people visit.
 * Scrapers can call revalidateTag("deals") to publish immediately.
 */
export async function getActiveDeals(): Promise<Deal[]> {
  "use cache";
  cacheLife("minutes");
  cacheTag("deals");

  const supabase = getSupabase();
  if (!supabase) return seedFallback();

  const { data, error } = await supabase.from("active_deals").select("*");
  if (error) throw new Error(`Failed to load deals: ${error.message}`);
  return data as Deal[];
}

/** Deals for one tab, filtered and sorted at request time. */
export async function getDeals(query: DealQuery): Promise<Deal[]> {
  return sortDeals(filterDeals(await getActiveDeals(), query));
}

function seedFallback(): Deal[] {
  const now = new Date().toISOString();
  return buildSeedDeals().map((d, i) => ({
    ...d,
    id: d.id ?? `seed-${i}`,
    created_at: d.created_at ?? now,
  }));
}

export function filterDeals(deals: Deal[], { category, filters = [] }: DealQuery): Deal[] {
  // Re-check the time window: the cached list can be up to a minute old.
  const now = Date.now();
  return deals.filter((d) => {
    const expires = d.expires_at ? Date.parse(d.expires_at) : null;
    if (d.category !== category) return false;
    if (Date.parse(d.starts_at) > now || (expires !== null && expires <= now)) return false;
    // Tab 2 only lists trials that keep the full period after cancelling.
    if (category === "free_trial" && !d.instant_cancel_safe) return false;
    if (filters.includes("no-card") && d.requires_credit_card) return false;
    if (filters.includes("no-account") && d.requires_account) return false;
    if (filters.includes("ending-soon") && (expires === null || expires > now + ENDING_SOON_MS))
      return false;
    return true;
  });
}

const isEpic = (d: Deal) => d.source_key?.startsWith("epic:") ?? false;
/** Store giveaways anyone can claim online, wherever they live. */
const isOnlineGiveaway = (d: Deal) => /^(gog|steam):/.test(d.source_key ?? "");

/**
 * The featured spot at the top of Pure Freebies. It should be something any
 * visitor can claim, so restaurant and in-store freebies (most of the feed,
 * and often a chain with few locations) are never picked automatically:
 *   1. deals an admin featured by hand (other than Epic's automatic flag),
 *   2. otherwise a GOG or Steam giveaway, the one ending soonest (rarer than
 *      Epic's weekly games, so worth the spotlight while they last),
 *   3. otherwise Epic's featured games.
 * Expects the list already sorted (sortDeals), so the first candidate ends soonest.
 */
export function pickHeroes(deals: Deal[]): Deal[] {
  const handPicked = deals.filter((d) => d.is_hero_featured && !isEpic(d));
  if (handPicked.length) return handPicked;
  const giveaway = deals.find(isOnlineGiveaway);
  if (giveaway) return [giveaway];
  return deals.filter((d) => d.is_hero_featured);
}

/** itch.io games are plentiful but small: they always sort after everything else. */
export const ITCH_MERCHANT = "itch.io";
const sourceRank = (d: Deal) => (d.merchant === ITCH_MERCHANT ? 1 : 0);

/** Longest trial first, then featured, then non-itch, then soonest-expiring, then newest. */
export function sortDeals(deals: Deal[]): Deal[] {
  const exp = (d: Deal) => (d.expires_at ? Date.parse(d.expires_at) : Infinity);
  return [...deals].sort(
    (a, b) =>
      (b.trial_duration_days ?? -1) - (a.trial_duration_days ?? -1) ||
      Number(b.is_hero_featured) - Number(a.is_hero_featured) ||
      sourceRank(a) - sourceRank(b) ||
      exp(a) - exp(b) ||
      Date.parse(b.created_at) - Date.parse(a.created_at),
  );
}
