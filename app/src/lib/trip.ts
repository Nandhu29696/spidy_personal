import { uaeClock } from "./types";

/**
 * The trip in the Ask SPIDY suggestions: about three weeks out, ten nights
 * long, so the Travel agent (trip_check) has real dates to check the family's
 * documents against. With the synthetic demo family it finds Adam's expired
 * passport and Omar's visa running out mid-trip.
 */
export function tripDates(todayIso?: string): { from: string; to: string } {
  const base = todayIso && /^\d{4}-\d{2}-\d{2}/.test(todayIso) ? todayIso.slice(0, 10) : uaeClock().slice(0, 10);
  const add = (n: number) => {
    const d = new Date(`${base}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  };
  return { from: add(20), to: add(30) };
}

/** The suggestions with the trip question second. */
export function withTrip(list: string[], trip: string): string[] {
  return list.length ? [list[0], trip, ...list.slice(1)] : [trip];
}
