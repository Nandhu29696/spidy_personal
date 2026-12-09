import React, { createContext, useContext } from "react";

export interface Theme {
  product: "business" | "personal";
  bg: string;
  panel: string;
  panel2: string;
  line: string;
  text: string;
  muted: string;
  accent: string;
  accent2: string;
  onAccent: string;
  ok: string;
  due: string;
  urgent: string;
  expired: string;
  radius: number;
  dark: boolean;
}

// Business: the night-shift mission console. Personal: warm daylight, large type.
export const businessTheme: Theme = {
  product: "business", bg: "#070912", panel: "#0E1224", panel2: "#141A33", line: "#222A4D",
  text: "#E8ECFF", muted: "#8A93BD", accent: "#5B8CFF", accent2: "#9B6BFF", onAccent: "#FFFFFF",
  ok: "#2FD39A", due: "#F5C451", urgent: "#FF8A4C", expired: "#FF4F6D", radius: 14, dark: true,
};

export const personalTheme: Theme = {
  product: "personal", bg: "#F6F3EE", panel: "#FFFFFF", panel2: "#F1ECE4", line: "#E4DCCF",
  text: "#1D2420", muted: "#66706A", accent: "#0E7A6C", accent2: "#D9822B", onAccent: "#FFFFFF",
  ok: "#1E9E6A", due: "#C58A00", urgent: "#D9622B", expired: "#C7354B", radius: 18, dark: false,
};

const ThemeContext = createContext<Theme>(businessTheme);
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

/** Colour per agent role, shared by the graph and the trace. */
export function agentColor(t: Theme, agent: string): string {
  const map: Record<string, string> = {
    listener: t.muted, guardian: t.expired, spidy: t.accent, brain: t.accent, planner: t.accent2,
    reader: "#22B8CF", doer: t.ok, watcher: t.due, gate: t.urgent,
  };
  return map[agent] ?? t.muted;
}
