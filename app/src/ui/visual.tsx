// SPIDY Night visuals from the approved screens. Every number drawn here comes
// from planner output (overview documents and their days_left); nothing is
// decorative data. Colour is never the only cue: each visual has text beside it.
import React from "react";
import { View } from "react-native";
import Svg, { Circle, Defs, G, LinearGradient, Path, RadialGradient, Stop } from "react-native-svg";

import type { DocStatus } from "../lib";
import { useI18n } from "../i18n";
import { T } from "./text";
import { statusColor, useTheme } from "./theme";

/** SPIDY's mark: a mint-violet-gold orb. */
export function Orb({ size = 36 }: { size?: number }) {
  return (
    // The hiding props sit on a View: react-native-svg hands its own props to the
    // DOM on web, where importantForAccessibility is not a valid attribute.
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
    <Svg width={size} height={size} viewBox="0 0 36 36">
      <Defs>
        <LinearGradient id="orbRing" x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor="#3EE6B8" />
          <Stop offset="0.35" stopColor="#7CC4FF" />
          <Stop offset="0.65" stopColor="#A99BFF" />
          <Stop offset="1" stopColor="#F2C26B" />
        </LinearGradient>
        <RadialGradient id="orbCore" cx="0.35" cy="0.35" r="0.75">
          <Stop offset="0" stopColor="#F2F6F4" />
          <Stop offset="0.7" stopColor="#3EE6B8" />
        </RadialGradient>
      </Defs>
      <Circle cx="18" cy="18" r="18" fill="url(#orbRing)" />
      <Circle cx="18" cy="18" r="9" fill="url(#orbCore)" opacity={0.92} />
    </Svg>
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

const AVATAR_BG = ["#24524B", "#3B3463", "#5A4520", "#1F3D52"];

/** Initials avatar; the ring colour is the person's most severe status. */
export function Avatar({ name, index = 0, size = 44, status }: { name: string; index?: number; size?: number; status?: string }) {
  const t = useTheme();
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("");
  const ring = status ? statusColor(t, status) : null;
  return (
    <View style={{ padding: ring ? 2 : 0, borderRadius: 999, borderWidth: ring ? 2 : 0, borderColor: ring ?? "transparent" }}>
      <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: AVATAR_BG[index % AVATAR_BG.length], alignItems: "center", justifyContent: "center" }}>
        <T w={800} size={Math.round(size * 0.34)} style={{ fontFamily: "PlusJakartaSans_800ExtraBold" }}>{initials}</T>
      </View>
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

/** Ring of the household's documents: expired, due soon, valid. */
export function ReadinessRing({ r, size = 112 }: { r: Readiness; size?: number }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const radius = 46;
  const C = 2 * Math.PI * radius;
  const parts = [
    { n: r.expired, c: t.expired },
    { n: r.due, c: t.due },
    { n: r.ok, c: t.ok },
  ].filter((p) => p.n > 0);
  const gap = parts.length > 1 ? 6 : 0;
  let start = 0;
  const toRenew = r.expired + r.due;
  return (
    <View style={{ width: size, height: size }}
      accessible accessibilityLabel={`${toRenew} ${tr("readiness.toRenew")} ${tr("readiness.of", { n: r.total })}`}>
      <Svg width={size} height={size} viewBox="0 0 112 112">
        {/* An SVG transform string: on web, rotation/origin props become an invalid
            transform-origin DOM attribute. Start the ring at 12 o'clock. */}
        <G transform="rotate(-90 56 56)">
          <Circle cx="56" cy="56" r={radius} fill="none" stroke={t.raised} strokeWidth={12} />
          {parts.map((p, i) => {
            const len = Math.max((C * p.n) / Math.max(r.total, 1) - gap, 1);
            const el = (
              <Circle key={i} cx="56" cy="56" r={radius} fill="none" stroke={p.c} strokeWidth={12} strokeLinecap="round"
                strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-(start + gap / 2)} />
            );
            start += (C * p.n) / Math.max(r.total, 1);
            return el;
          })}
        </G>
      </Svg>
      <View style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, alignItems: "center", justifyContent: "center" }}>
        <T w={800} size={26} style={{ lineHeight: 30 }}>{toRenew}</T>
        <T size={11} muted style={{ lineHeight: 14 }}>{tr("readiness.of", { n: r.total })}</T>
        <T size={11} muted style={{ lineHeight: 14 }}>{tr("readiness.toRenew")}</T>
      </View>
    </View>
  );
}

const TL_FROM = -7;
const TL_TO = 90;

/** 90-day timeline: one marker per day that has documents ending, with the count. */
export function Timeline90({ days }: { days: { days_left: number; status: string }[] }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  // Positions are percentages of the track, so nothing waits for a layout measurement.
  const pos = (d: number) => ((Math.min(Math.max(d, TL_FROM), TL_TO) - TL_FROM) / (TL_TO - TL_FROM)) * 100;
  const groups = new Map<number, { n: number; status: string }>();
  const rank: Record<string, number> = { expired: 3, urgent: 2, due: 1, ok: 0 };
  for (const d of days) {
    if (d.days_left > TL_TO) continue;
    const key = Math.max(d.days_left, TL_FROM);
    const g = groups.get(key) ?? { n: 0, status: d.status };
    g.n++;
    if ((rank[d.status] ?? 0) > (rank[g.status] ?? 0)) g.status = d.status;
    groups.set(key, g);
  }
  // In Arabic, time runs right to left: mirror by measuring from the right edge.
  const at = (pct: number, width: number) =>
    rtl ? { right: `${pct}%` as const, marginRight: -width / 2 } : { left: `${pct}%` as const, marginLeft: -width / 2 };
  const ticks = [
    { d: 0, label: tr("readiness.today"), today: true },
    { d: 30, label: tr("readiness.days", { n: 30 }) },
    { d: 60, label: tr("readiness.days", { n: 60 }) },
    { d: 90, label: tr("readiness.days", { n: 90 }) },
  ];
  return (
    <View style={{ height: 72, marginHorizontal: 22 }}
      accessible accessibilityLabel={[...groups.entries()].map(([d, g]) => `${g.n} · ${d < 0 ? tr("readiness.expired") : tr("readiness.days", { n: d })}`).join(", ")}>
      <>
          <View style={{ position: "absolute", left: 0, right: 0, top: 34, height: 4, borderRadius: 2, backgroundColor: t.raised }} />
          <View style={{ position: "absolute", top: 22, height: 28, width: 2, backgroundColor: t.gold, ...at(pos(0), 2) }} />
          {[...groups.entries()].map(([d, g]) => (
            <View key={d} style={{ position: "absolute", top: 8, width: 24, alignItems: "center", ...at(pos(d), 24) }}>
              <T w={800} size={11} style={{ lineHeight: 14 }}>{g.n}</T>
              <View style={{ marginTop: 3, width: 16, height: 16, borderRadius: 8, borderWidth: 3, borderColor: t.panel, backgroundColor: statusColor(t, g.status) }} />
            </View>
          ))}
          {ticks.map((k) => (
            <View key={k.d} style={{ position: "absolute", top: 54, width: 60, alignItems: "center", ...at(pos(k.d), 60) }}>
              <T w={k.today ? 800 : 500} size={11} color={k.today ? t.gold : t.muted} style={{ lineHeight: 14 }}>{k.label}</T>
            </View>
          ))}
      </>
    </View>
  );
}

/** Colour strip from a SHA-256 hex string, so two people can compare a payload
 * hash at a glance. Decorative only: the hex is always shown beside it. */
export function VisualHash({ hash }: { hash: string }) {
  const blocks = [];
  for (let i = 0; i < 8; i++) {
    const n = parseInt(hash.slice(i * 8, i * 8 + 8), 16);
    if (Number.isNaN(n)) break;
    blocks.push(`hsl(${n % 360}, 72%, ${52 + ((n >>> 9) % 14)}%)`);
  }
  return (
    <View style={{ flexDirection: "row", gap: 4, direction: "ltr" }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {blocks.map((c, i) => (
        <View key={i} style={{ flex: 1, height: 10, borderRadius: 3, backgroundColor: c }} />
      ))}
    </View>
  );
}

/** Thin 8-point-star (mashrabiya) line pattern for hero cards. */
export function StarPattern({ width, height, color = "#CFE5DF" }: { width: number; height: number; color?: string }) {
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
