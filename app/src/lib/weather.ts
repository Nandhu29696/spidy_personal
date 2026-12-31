/** Today's weather for the brief (GET /compliance/briefing/weather, Open-Meteo data). */
export type TodayWeather = {
  available: boolean;
  city?: string; date?: string; now_c?: number | null; high_c?: number | null; low_c?: number | null;
  rain_chance_pct?: number | null; conditions?: string; weather_code?: number | null;
  source?: string; source_url?: string;
};

/** The words key (weather.sky.*) for a WMO weather code, as Open-Meteo documents them. */
export function skyOf(code: number | null | undefined, rainChance?: number | null): string {
  const c = typeof code === "number" ? code : -1;
  // A dry sky is not promised for a day that will probably be wet: the same limit as the chat's answer (weather.py).
  if (c >= 0 && c <= 3 && (rainChance ?? 0) >= 50) return "rain_likely";
  if (c === 0 || c === 1) return "clear";
  if (c === 2) return "partly";
  if (c === 3) return "cloudy";
  if (c === 45 || c === 48) return "fog";
  if (c >= 51 && c <= 57) return "drizzle";
  if ((c >= 61 && c <= 67)) return "rain";
  if (c >= 80 && c <= 82) return "showers";
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return "snow";
  if (c >= 95) return "thunder";
  return "unknown";
}

/** The key for an emirate's name (weather.city.*); unknown names are shown as given. */
export function cityKey(city: string | undefined): string {
  return (city ?? "").trim().toLowerCase().replace(/\s+/g, "_");
}
