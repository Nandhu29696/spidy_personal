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
  radius: number;
  radiusInner: number;
  radiusControl: number;
  /** Depth: a soft shadow under it and a faint light along its top edge. `card` for cards, `pop` for what floats above them. */
  card: { boxShadow: string };
  pop: { boxShadow: string };
  dark: boolean;
}

const DEPTH = {
  card: { boxShadow: "0px 8px 24px rgba(0,0,0,0.28), inset 0px 1px 0px rgba(255,255,255,0.05)" },
  pop: { boxShadow: "0px 24px 64px rgba(0,0,0,0.55), inset 0px 1px 0px rgba(255,255,255,0.08)" },
};

// Business: the night-shift mission console (unchanged).
export const businessTheme: Theme = {
  product: "business", bg: "#070912", panel: "#0E1224", panel2: "#141A33", raised: "#1A2142", line: "#222A4D", lineStrong: "#5A6596",
  text: "#E8ECFF", muted: "#8A93BD", accent: "#5B8CFF", accent2: "#9B6BFF", onAccent: "#FFFFFF",
  gold: "#F5C451", violet: "#9B6BFF", focus: "#7CC4FF", hero: "#1A2142", hero2: "#141A33", heroMuted: "#C9D2F5",
  ok: "#2FD39A", due: "#F5C451", urgent: "#FF8A4C", expired: "#FF4F6D",
  okTint: "#10302A", dueTint: "#33290F", urgentTint: "#3A2414", expiredTint: "#3A1820", accentTint: "#17224A", violetTint: "#1E1F3D",
  radius: 14, radiusInner: 12, radiusControl: 10, dark: true, ...DEPTH,
};

// Personal: SPIDY Night, the approved brand theme (design/tokens.json set "brand",
// ADR 0004). Every pair used here is in design/contrast-pairs-brand.json.
export const personalTheme: Theme = {
  product: "personal", bg: "#08100F", panel: "#0F1A19", panel2: "#152422", raised: "#1B2D2B", line: "#223532", lineStrong: "#5E7C77",
  text: "#F2F6F4", muted: "#A7B8B3", accent: "#3EE6B8", accent2: "#F2C26B", onAccent: "#03241C",
  gold: "#F2C26B", violet: "#A99BFF", focus: "#7CC4FF", hero: "#0C4B45", hero2: "#0B3340", heroMuted: "#CFE5DF",
  ok: "#4ADE9B", due: "#F7C548", urgent: "#FF9A5A", expired: "#FF6B81",
  okTint: "#12302A", dueTint: "#33290F", urgentTint: "#3A2414", expiredTint: "#3A1820", accentTint: "#0F3A33", violetTint: "#1E1F3D",
  radius: 24, radiusInner: 16, radiusControl: 14, dark: true, ...DEPTH,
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

/** Colour per agent role, shared by the graph and the trace (brand role aliases). The Guardian is green:
 *  red is kept for a step that blocked something. */
export function agentColor(t: Theme, agent: string): string {
  const map: Record<string, string> = {
    listener: t.muted, guardian: t.ok, spidy: t.accent, brain: t.accent, planner: t.gold,
    reader: t.focus, doer: t.ok, watcher: t.due, gate: t.urgent, memory: t.violet, scout: t.focus, travel: t.accent2, weather: t.focus, news: t.gold, notifier: t.due, email: t.violet, artist: t.accent2,
  };
  return map[agent] ?? t.muted;
}
