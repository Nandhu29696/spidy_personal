// SPIDY Night visuals from the approved screens. Every number drawn here comes
// from planner output (overview documents and their days_left); nothing is
// decorative data. Colour is never the only cue: each visual has text beside it.
import React, { createContext, useContext } from "react";
import { Image, View } from "react-native";
import Svg, { Path } from "react-native-svg";

import type { DocStatus } from "../lib";
import { T } from "./text";
import { statusBlock, statusColor, useTheme } from "./theme";

/** SPIDY's logo: the robot at its desk, in a circle. Decorative: the name is always beside it. */
export function Logo({ size = 36 }: { size?: number }) {
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Image source={require("../../assets/spidy-logo.png")} style={{ width: size, height: size }} />
    </View>
  );
}

export function Wordmark() {
  const t = useTheme();
  // Always Latin and left-to-right, whatever the UI language.
  return (
    <T w={800} size={18} style={{ letterSpacing: 2, fontFamily: "PlusJakartaSans_800ExtraBold", writingDirection: "ltr" }}>
      SPIDY<T w={800} size={18} color={t.accent} style={{ fontFamily: "PlusJakartaSans_800ExtraBold" }}>.</T>
    </T>
  );
}

/** The household's names in one order, so a person keeps one avatar colour on every screen. */
export const PeopleOrder = createContext<string[]>([]);

/** A person's avatar colour: by their place in the household, or by their name when they are not in it. */
export function avatarColor(name: string, people: string[], colors: string[]): string {
  const at = people.indexOf(name);
  return colors[(at >= 0 ? at : [...name].reduce((sum, c) => sum + c.charCodeAt(0), 0)) % colors.length];
}

/** Each person's colour, by name: the same on their badge and on their line in Home's map. */
export function usePersonColor(): (name: string) => string {
  const people = useContext(PeopleOrder);
  const t = useTheme();
  return (name) => avatarColor(name, people, t.avatars);
}

/** A person's round badge: the first letter of their name on their own colour. */
export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  const people = useContext(PeopleOrder);
  const t = useTheme();
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: avatarColor(name, people, t.avatars), alignItems: "center", justifyContent: "center" }}>
      <T w={700} size={Math.round(size * 0.46)} color={t.onAvatar} style={{ fontFamily: "PlusJakartaSans_700Bold" }}>{[...name.trim()][0]?.toUpperCase()}</T>
    </View>
  );
}

export type Readiness = { expired: number; due: number; ok: number; total: number };

/** Count documents by status: expired, due (urgent or due) and valid. */
export function readiness(docs: DocStatus[]): Readiness {
  const r = { expired: 0, due: 0, ok: 0, total: docs.length };
  for (const d of docs) {
    if (d.status === "expired") r.expired++;
    else if (d.status === "ok") r.ok++;
    else r.due++;
  }
  return r;
}

const WORST_FIRST: Record<string, number> = { expired: 0, urgent: 1, due: 2 };

/** One square-ended block for each document, in the colour of its status, the ones to renew first. */
export function StatusBlocks({ docs }: { docs: { status: string; days_left: number }[] }) {
  const t = useTheme();
  const sorted = [...docs].sort((a, b) => (WORST_FIRST[a.status] ?? 3) - (WORST_FIRST[b.status] ?? 3) || a.days_left - b.days_left);
  // The counts under it say the same in words.
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", gap: sorted.length > 40 ? 2 : 4 }}>
      {sorted.map((d, k) => <View key={k} style={{ flex: 1, height: 14, backgroundColor: statusBlock(t, d.status) }} />)}
    </View>
  );
}

/** How many documents have each status: the number, with its word under it. */
export function StatusCounts({ counts }: { counts: { status: string; n: number; label: string }[] }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: 28, rowGap: 8 }}>
      {counts.map((c) => (
        <View key={c.status} accessible accessibilityLabel={`${c.n} ${c.label}`}>
          <T w={600} size={24} color={statusColor(t, c.status)} style={{ fontSize: 24, lineHeight: 34 }}>{c.n}</T>
          <T size={13} muted>{c.label}</T>
        </View>
      ))}
    </View>
  );
}

/** Thin 8-point-star (mashrabiya) line pattern for hero cards. */
export function StarPattern({ width, height, color }: { width: number; height: number; color: string }) {
  const cell = 44;
  const stars = [];
  for (let y = 0; y < height + cell; y += cell) {
    for (let x = 0; x < width + cell; x += cell) {
      const cx = x + 22;
      const cy = y + 22;
      const s = 9;
      // Two overlapping squares make the 8-point star.
      stars.push(
        <Path key={`${x}-${y}`} fill="none" stroke={color} strokeWidth={1} opacity={0.12}
          d={`M${cx - s} ${cy - s}h${2 * s}v${2 * s}h${-2 * s}z M${cx} ${cy - s * 1.41}l${s * 1.41} ${s * 1.41}l${-s * 1.41} ${s * 1.41}l${-s * 1.41} ${-s * 1.41}z`} />,
      );
    }
  }
  return (
    <View style={{ position: "absolute", top: 0, left: 0 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width={width} height={height}>
        {stars}
      </Svg>
    </View>
  );
}
