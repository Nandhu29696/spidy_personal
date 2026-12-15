// Words for when AI does not answer: its two limits (ADR 0028, ADR 0030), which are the hourly rate limit
// (429 rate_limited, Retry-After in minutes) and the monthly allowance
// (429 quota_exceeded, renews on a date), and the person's own switch
// (403 ai_consent_off: AI processing outside the UAE is off). Null for any
// other error.
type Tr = (key: string, vars?: Record<string, string | number>) => string;
type DateFmt = (iso: string, withWeekday?: boolean) => string;

export function limitMessage(e: any, tr: Tr, date: DateFmt): string | null {
  if (e?.code === "quota_exceeded") {
    const iso = e?.problem?.renews_on;
    return tr("ask.quotaReached", { date: typeof iso === "string" ? date(iso, false) : "" });
  }
  if (e?.code === "ai_consent_off") return tr("ask.aiOff");
  if (e?.status === 429 && e?.retryAfter) {
    return tr("ask.rateLimited", { minutes: Math.max(1, Math.ceil(e.retryAfter / 60)) });
  }
  return null;
}
