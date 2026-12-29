// Words for when AI does not answer: its two limits (ADR 0028, ADR 0030), which are the hourly rate limit
// (429 rate_limited, Retry-After in minutes) and the monthly allowance
// (429 quota_exceeded, renews on a date), the whole server's day
// (429 daily_budget_reached, ADR 0069), and the person's own switch
// (403 ai_consent_off: AI processing outside the UAE is off). Null for any
// other error.
type Tr = (key: string, vars?: Record<string, string | number>) => string;
type DateFmt = (iso: string, withWeekday?: boolean) => string;

/** The judge demo (ADR 0048): a new demo family starts with a full allowance, so that is the advice, not next month. */
export const DEMO = process.env.EXPO_PUBLIC_SPIDY_DEMO === "1";

/** The demo shows only the main parts of each screen; the rest waits behind "Show all" or on its own tab.
 *  Nothing is removed: set this to false to show everything again. Real accounts always see everything. */
export const SIMPLE = DEMO;

export function limitMessage(e: any, tr: Tr, date: DateFmt, demo: boolean = DEMO): string | null {
  if (e?.code === "file_too_long") return tr("chat.attach.tooLong");
  if (e?.code === "daily_budget_reached") return tr("ask.dailyReached");
  if (e?.code === "quota_exceeded") {
    if (demo) return tr("ask.quotaReachedDemo");
    const iso = e?.problem?.renews_on;
    return tr("ask.quotaReached", { date: typeof iso === "string" ? date(iso, false) : "" });
  }
  if (e?.code === "ai_consent_off") return tr("ask.aiOff");
  if (e?.status === 429 && e?.retryAfter) {
    return tr("ask.rateLimited", { minutes: Math.max(1, Math.ceil(e.retryAfter / 60)) });
  }
  return null;
}
