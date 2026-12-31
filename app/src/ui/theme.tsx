// Every colour in the app, each under one name with a Day value and a Night value.
// No other file holds a colour (public/theme.js repeats Night's page background).
import * as SecureStore from "expo-secure-store";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Appearance, Platform } from "react-native";

export interface Theme {
  product: "business" | "personal";
  bg: string;
  panel: string;
  panel2: string;
  raised: string;
  line: string;
  lineStrong: string;
  text: string;
  muted: string;
  accent: string;
  accent2: string;
  onAccent: string;
  gold: string;
  violet: string;
  focus: string;
  hero: string;
  hero2: string;
  heroLine: string;
  heroMuted: string;
  /** On the brief card and the person's own chat message: their text, and the brief's main button. */
  onHero: string;
  heroButton: string;
  onHeroButton: string;
  ok: string;
  due: string;
  urgent: string;
  expired: string;
  okTint: string;
  dueTint: string;
  urgentTint: string;
  expiredTint: string;
  /** The number on a red count. */
  onExpired: string;
  accentTint: string;
  violetTint: string;
  /** One quiet colour per person. */
  avatars: string[];
  /** The letters on an avatar. */
  onAvatar: string;
  /** Behind a pop-up. */
  scrim: string;
  radius: number;
  radiusInner: number;
  radiusControl: number;
  /** Depth: a soft shadow under it and a faint light along its top edge. `card` for cards and pop-ups; `inner` for boxes inside them (the light only). */
  card: { boxShadow: string };
  inner: { boxShadow: string };
  dark: boolean;
}

/** Every gap, padding and margin: an 8px scale, with 2, 4 and 12 for tight spots. */
export const SPACE = [0, 2, 4, 8, 12, 16, 24, 32, 48, 64, 120];

const DEPTH = {
  card: { boxShadow: "0px 8px 24px rgba(0,0,0,0.35), inset 0px 1px 0px rgba(255,255,255,0.05)" },
  inner: { boxShadow: "inset 0px 1px 0px rgba(255,255,255,0.05)" },
};

// Business: the night-shift mission console (unchanged).
export const businessTheme: Theme = {
  product: "business", bg: "#070912", panel: "#0E1224", panel2: "#141A33", raised: "#1A2142", line: "#222A4D", lineStrong: "#5A6596",
  text: "#E8ECFF", muted: "#8A93BD", accent: "#5B8CFF", accent2: "#9B6BFF", onAccent: "#FFFFFF",
  gold: "#F5C451", violet: "#9B6BFF", focus: "#7CC4FF", hero: "#1A2142", hero2: "#141A33", heroLine: "#222A4D", heroMuted: "#C9D2F5", onHero: "#E8ECFF", heroButton: "#5B8CFF", onHeroButton: "#FFFFFF",
  ok: "#2FD39A", due: "#F5C451", urgent: "#FF8A4C", expired: "#FF4F6D",
  okTint: "#10302A", dueTint: "#33290F", urgentTint: "#3A2414", expiredTint: "#3A1820", accentTint: "#17224A", violetTint: "#1E1F3D",
  avatars: ["#24524B", "#3B3463", "#5A4520", "#1F3D52"], onAvatar: "#E8ECFF", onExpired: "#070912", scrim: "rgba(0,0,0,0.55)",
  radius: 14, radiusInner: 12, radiusControl: 10, dark: true, ...DEPTH,
};

// Personal, Night: the look of the live site, the approved brand theme (design/tokens.json set "brand",
// ADR 0004, softened after the design review of 29 Dec 2026). One colour, one meaning:
// green = buttons, active, valid; red = expired, errors; amber = due soon; violet = the
// "AI agent" label. Everything else is neutral. Pairs: design/contrast-pairs-brand.json.
export const nightTheme: Theme = {
  product: "personal", bg: "#0B1413", panel: "#13201E", panel2: "#1B2B28", raised: "#22342F", line: "#263835", lineStrong: "#6B8781",
  text: "#E8EFED", muted: "#9DB0AB", accent: "#4FC3A1", accent2: "#9DB0AB", onAccent: "#0B1413",
  gold: "#9DB0AB", violet: "#A9A3DB", focus: "#4FC3A1", hero: "#0C4B45", hero2: "#0B3340", heroLine: "#1E6B60", heroMuted: "#CFE5DF", onHero: "#E8EFED", heroButton: "#4FC3A1", onHeroButton: "#0B1413",
  ok: "#4FC3A1", due: "#DDB266", urgent: "#DDB266", expired: "#E5808A",
  okTint: "#1A3831", dueTint: "#332D1F", urgentTint: "#332D1F", expiredTint: "#352628", accentTint: "#1A3831", violetTint: "#1B2B28",
  avatars: ["#2B4C46", "#3C4058", "#4C4537", "#2F4558"], onAvatar: "#E8EFED", onExpired: "#0B1413", scrim: "rgba(0,0,0,0.55)",
  radius: 22, radiusInner: 14, radiusControl: 14, dark: true, ...DEPTH,
};

// Personal, Day: the same pages on white. Blue = buttons and active, to go with the brief card; green = valid only. All dark enough to read on white.
export const dayTheme: Theme = {
  product: "personal", bg: "#F5F7FA", panel: "#FFFFFF", panel2: "#EEF2F7", raised: "#E4EAF2", line: "#DAE2EC", lineStrong: "#74859B",
  text: "#131E2B", muted: "#4F5F70", accent: "#1F5FA8", accent2: "#4F5F70", onAccent: "#FFFFFF",
  gold: "#4F5F70", violet: "#574BA8", focus: "#1F5FA8", hero: "#1F3F6E", hero2: "#1F3F6E", heroLine: "#1F3F6E", heroMuted: "#D3E0F2",
  onHero: "#FFFFFF", heroButton: "#FFFFFF", onHeroButton: "#1F3F6E",
  ok: "#0A7258", due: "#855600", urgent: "#855600", expired: "#BE2D38",
  okTint: "#E2F2EC", dueTint: "#F8EFDD", urgentTint: "#F8EFDD", expiredTint: "#FBECED", accentTint: "#E1ECF9", violetTint: "#EEF2F7",
  avatars: ["#2B4C46", "#3C4058", "#4C4537", "#2F4558"], onAvatar: "#FFFFFF", onExpired: "#FFFFFF", scrim: "rgba(19,30,43,0.45)",
  radius: 22, radiusInner: 14, radiusControl: 14, dark: false,
  card: { boxShadow: "0px 4px 16px rgba(19,30,43,0.08)" }, inner: { boxShadow: "none" },
};

/** Day only: set this to false. The switch disappears and everyone sees Day (also remove the "night" line in public/theme.js). */
export const NIGHT_READY = true;

export type Mode = "day" | "night";
export const themes: Record<Mode, Theme> = { day: dayTheme, night: nightTheme };
export const THEME_KEY = "spidy.theme";

/** The person's choice on this device; Day until they change it. Read at once, so the other theme never flashes. */
function savedMode(): Mode {
  if (!NIGHT_READY) return "day";
  try {
    const v = Platform.OS === "web" ? globalThis.localStorage?.getItem(THEME_KEY) : SecureStore.getItem(THEME_KEY);
    return v === "night" ? "night" : "day";
  } catch {
    return "day";
  }
}

function saveMode(mode: Mode): void {
  try {
    if (Platform.OS === "web") globalThis.localStorage?.setItem(THEME_KEY, mode);
    else SecureStore.setItem(THEME_KEY, mode);
  } catch {
    // A preference only; losing it is harmless.
  }
}

const ThemeContext = createContext<Theme>(dayTheme);
const AppearanceContext = createContext<{ mode: Mode; setMode: (mode: Mode) => void }>({ mode: "day", setMode: () => {} });

/** Day or Night for everything inside, or one fixed `theme`. Changing it only repaints: nothing is remounted. */
export function ThemeProvider({ theme, children }: { theme?: Theme; children: React.ReactNode }) {
  const [mode, setState] = useState<Mode>(savedMode);
  const shown = theme ?? themes[mode];
  const setMode = useCallback((next: Mode) => {
    setState(next);
    saveMode(next);
  }, []);
  useEffect(() => {
    if (Platform.OS !== "web") Appearance.setColorScheme(shown.dark ? "dark" : "light"); // the phone's own dialogs and pickers
    if (Platform.OS !== "web" || typeof document === "undefined") return;
    // The browser's own parts: the page behind the app, scroll bars, date pickers and the bar around the page.
    const root = document.documentElement;
    root.style.backgroundColor = shown.bg;
    root.style.colorScheme = shown.dark ? "dark" : "light";
    root.style.setProperty("--spidy-focus", shown.focus);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", shown.bg);
    document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", shown.dark ? "dark" : "light");
  }, [shown]);
  const appearance = useMemo(() => ({ mode, setMode }), [mode, setMode]);
  return (
    <AppearanceContext.Provider value={appearance}>
      <ThemeContext.Provider value={shown}>{children}</ThemeContext.Provider>
    </AppearanceContext.Provider>
  );
}
export const useTheme = () => useContext(ThemeContext);
export const useAppearance = () => useContext(AppearanceContext);

export function statusColor(t: Theme, status: string): string {
  switch (status) {
    case "ok":
      return t.ok;
    case "due_soon":
    case "due":
    case "soon":
      return t.due;
    case "urgent":
    case "blocked":
      return t.urgent;
    case "expired":
      return t.expired;
    default:
      return t.muted;
  }
}

export function statusTint(t: Theme, status: string): string {
  switch (status) {
    case "ok":
      return t.okTint;
    case "due_soon":
    case "due":
    case "soon":
      return t.dueTint;
    case "urgent":
    case "blocked":
      return t.urgentTint;
    case "expired":
      return t.expiredTint;
    default:
      return t.panel2;
  }
}

/** Colour per agent, shared by the graph and the trace: neutral, with the Guardian green. Red is kept for a step that blocked something. */
export function agentColor(t: Theme, agent: string): string {
  return agent === "guardian" ? t.ok : t.muted;
}
