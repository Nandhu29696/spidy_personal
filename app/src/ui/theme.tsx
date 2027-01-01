// Every colour in the app, each under one name with a Day value and a Night value.
// No other file holds a colour (public/theme.js repeats the two page backgrounds).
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
  /** Due soon as a block of colour; `due` is for words. */
  dueBlock: string;
  urgent: string;
  expired: string;
  /** The number on a red count. */
  onExpired: string;
  /** The box and its border around something already approved. */
  approved: string;
  approvedLine: string;
  okTint: string;
  dueTint: string;
  urgentTint: string;
  expiredTint: string;
  accentTint: string;
  violetTint: string;
  /** One colour per person, everywhere: their line on Home's map and their round badge. Never a status colour. */
  avatars: string[];
  /** The letter on a badge. */
  onAvatar: string;
  /** Behind a pop-up. */
  scrim: string;
  radius: number;
  radiusInner: number;
  radiusControl: number;
  /** Depth: `card` is the soft shadow under pop-ups; `page` the very light one under Day's cards. Boxes inside them are flat. */
  card: { boxShadow: string };
  page: { boxShadow: string };
  inner: { boxShadow: string };
  dark: boolean;
}

/** Every gap, padding and margin, from the approved "day and night" pages. */
export const SPACE = [0, 2, 4, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 22, 24, 26, 28, 32, 48, 64, 120];

const FLAT = { boxShadow: "none" };
const DEPTH = { card: { boxShadow: "0px 8px 24px rgba(0,0,0,0.35)" }, page: FLAT, inner: FLAT };

// Business: the night-shift mission console (unchanged).
export const businessTheme: Theme = {
  product: "business", bg: "#070912", panel: "#0E1224", panel2: "#141A33", raised: "#1A2142", line: "#222A4D", lineStrong: "#5A6596",
  text: "#E8ECFF", muted: "#8A93BD", accent: "#5B8CFF", accent2: "#9B6BFF", onAccent: "#FFFFFF",
  gold: "#F5C451", violet: "#9B6BFF", focus: "#7CC4FF", hero: "#1A2142", hero2: "#141A33", heroLine: "#222A4D", heroMuted: "#C9D2F5",
  ok: "#2FD39A", due: "#F5C451", urgent: "#FF8A4C", expired: "#FF4F6D",
  okTint: "#10302A", dueTint: "#33290F", urgentTint: "#3A2414", expiredTint: "#3A1820", accentTint: "#17224A", violetTint: "#1E1F3D",
  onHero: "#E8ECFF", heroButton: "#5B8CFF", onHeroButton: "#FFFFFF", dueBlock: "#F5C451", onExpired: "#070912", approved: "#10302A", approvedLine: "#2FD39A",
  avatars: ["#24524B", "#3B3463", "#5A4520", "#1F3D52"], onAvatar: "#E8ECFF", scrim: "rgba(0,0,0,0.55)",
  radius: 14, radiusInner: 12, radiusControl: 10, dark: true, ...DEPTH,
};

// Personal: Day and Night, the approved design of 31 Dec 2026. One colour, one meaning: blue = buttons, active; green = valid, approved; red =
// expired, blocked; amber = due soon, caution; each person has a colour of their own.
// __tests__/design-test.ts checks the contrast of every pair in both.
const SHAPE = { radius: 10, radiusInner: 8, radiusControl: 8 };

export const dayTheme: Theme = {
  product: "personal", bg: "#F6F7FB", panel: "#FFFFFF", panel2: "#ECEFF8", raised: "#FFFFFF", line: "#DDE1EE", lineStrong: "#7F88A3",
  text: "#12162B", muted: "#535B76", accent: "#2342C4", accent2: "#535B76", onAccent: "#FFFFFF",
  gold: "#535B76", violet: "#2342C4", focus: "#2342C4",
  hero: "#1B2A78", hero2: "#1B2A78", heroLine: "#3A4BA8", heroMuted: "#D9E1FC", onHero: "#FFFFFF", heroButton: "#FFFFFF", onHeroButton: "#1B2A78",
  ok: "#0A7258", due: "#8A5A00", dueBlock: "#D9952B", urgent: "#8A5A00", expired: "#C22F3A", onExpired: "#FFFFFF",
  approved: "#E6F4EF", approvedLine: "#A9D3C5",
  okTint: "#E6F4EF", dueTint: "#F8EFDD", urgentTint: "#F8EFDD", expiredTint: "#FBECED", accentTint: "#E0E6FB", violetTint: "#ECEFF8",
  avatars: ["#0B7C86", "#A6521C", "#7A45C7", "#AD2F78", "#475569"], onAvatar: "#FFFFFF", scrim: "rgba(18,22,43,0.45)",
  ...SHAPE, dark: false,
  card: { boxShadow: "0px 8px 24px rgba(18,22,43,0.18)" }, page: { boxShadow: "0px 1px 2px rgba(18,22,43,0.05)" }, inner: FLAT,
};

export const nightTheme: Theme = {
  product: "personal", bg: "#0B0E1C", panel: "#141930", panel2: "#1B2140", raised: "#222A4E", line: "#272F55", lineStrong: "#6E78A3",
  text: "#EFF1FB", muted: "#A3ABCB", accent: "#9DB2FF", accent2: "#A3ABCB", onAccent: "#0B1030",
  gold: "#A3ABCB", violet: "#9DB2FF", focus: "#9DB2FF",
  hero: "#1B2A78", hero2: "#1B2A78", heroLine: "#3A4BA8", heroMuted: "#D3DCFA", onHero: "#F4F6FF", heroButton: "#9DB2FF", onHeroButton: "#0B1030",
  ok: "#4FC3A1", due: "#E0B05C", dueBlock: "#E0B05C", urgent: "#E0B05C", expired: "#F58A90", onExpired: "#2A0A0E",
  approved: "#173029", approvedLine: "#285247",
  okTint: "#173029", dueTint: "#332D1F", urgentTint: "#332D1F", expiredTint: "#352628", accentTint: "#232C5C", violetTint: "#1B2140",
  avatars: ["#5FD0D8", "#F2B38C", "#C9A6F5", "#F29BCB", "#D5DCE8"], onAvatar: "#0B0E1C", scrim: "rgba(0,0,0,0.55)",
  ...SHAPE, dark: true, ...DEPTH,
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

/** The same status as a block of colour, where it need not be read as text. */
export function statusBlock(t: Theme, status: string): string {
  const c = statusColor(t, status);
  return c === t.due || c === t.urgent ? t.dueBlock : c;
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
