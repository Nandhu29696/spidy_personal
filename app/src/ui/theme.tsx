import React, { createContext, useContext } from "react";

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
  ok: string;
  due: string;
  urgent: string;
  expired: string;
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
  /** Depth: `card` is the soft shadow under pop-ups. Cards on a page, and boxes inside them, are flat. */
  card: { boxShadow: string };
  inner: { boxShadow: string };
  dark: boolean;
}

/** Every gap, padding and margin, from the approved "live map" pages. */
export const SPACE = [0, 2, 4, 6, 8, 10, 11, 12, 14, 16, 18, 20, 22, 24, 28, 32, 48, 64, 120];

const DEPTH = {
  card: { boxShadow: "0px 8px 24px rgba(0,0,0,0.35), inset 0px 1px 0px rgba(255,255,255,0.05)" },
  inner: { boxShadow: "none" },
};

// Business: the night-shift mission console (unchanged).
export const businessTheme: Theme = {
  product: "business", bg: "#070912", panel: "#0E1224", panel2: "#141A33", raised: "#1A2142", line: "#222A4D", lineStrong: "#5A6596",
  text: "#E8ECFF", muted: "#8A93BD", accent: "#5B8CFF", accent2: "#9B6BFF", onAccent: "#FFFFFF",
  gold: "#F5C451", violet: "#9B6BFF", focus: "#7CC4FF", hero: "#1A2142", hero2: "#141A33", heroLine: "#222A4D", heroMuted: "#C9D2F5",
  ok: "#2FD39A", due: "#F5C451", urgent: "#FF8A4C", expired: "#FF4F6D",
  okTint: "#10302A", dueTint: "#33290F", urgentTint: "#3A2414", expiredTint: "#3A1820", accentTint: "#17224A", violetTint: "#1E1F3D",
  avatars: ["#24524B", "#3B3463", "#5A4520", "#1F3D52"], onAvatar: "#E8ECFF", scrim: "rgba(0,0,0,0.55)",
  radius: 14, radiusInner: 12, radiusControl: 10, dark: true, ...DEPTH,
};

// Personal: SPIDY Night, the approved brand theme (design/tokens.json set "brand",
// ADR 0004, softened after the design review of 29 Dec 2026). One colour, one meaning:
// green = buttons, active, valid; red = expired, errors; amber = due soon; violet = the
// "AI agent" label. Everything else is neutral. Pairs: design/contrast-pairs-brand.json.
export const personalTheme: Theme = {
  product: "personal", bg: "#0B1413", panel: "#13201E", panel2: "#1B2B28", raised: "#22342F", line: "#263835", lineStrong: "#6B8781",
  text: "#E8EFED", muted: "#9DB0AB", accent: "#4FC3A1", accent2: "#9DB0AB", onAccent: "#0B1413",
  gold: "#9DB0AB", violet: "#A9A3DB", focus: "#4FC3A1", hero: "#0C4B45", hero2: "#0B3340", heroLine: "#1E6B60", heroMuted: "#CFE5DF",
  ok: "#4FC3A1", due: "#DDB266", urgent: "#DDB266", expired: "#E5808A",
  okTint: "#1A3831", dueTint: "#332D1F", urgentTint: "#332D1F", expiredTint: "#352628", accentTint: "#1A3831", violetTint: "#1B2B28",
  avatars: ["#5BB8F0", "#F2B38C", "#C9A6F5", "#F29BCB", "#D5DCE8"], onAvatar: "#0B1311", scrim: "rgba(0,0,0,0.55)",
  radius: 10, radiusInner: 8, radiusControl: 8, dark: true, ...DEPTH,
};

const ThemeContext = createContext<Theme>(personalTheme);
export const ThemeProvider = ({ theme, children }: { theme: Theme; children: React.ReactNode }) => (
  <ThemeContext.Provider value={theme}>{children}</ThemeContext.Provider>
);
export const useTheme = () => useContext(ThemeContext);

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
