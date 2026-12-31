import React, { createContext, useContext } from "react";
import { ActivityIndicator, Platform, Pressable, StyleSheet, TextStyle, useWindowDimensions, View, ViewStyle } from "react-native";

import { hoverTitle } from "./hover";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { statusColor, useTheme } from "./theme";

/** True on every page but Home, whose cards are a little tighter on a wide screen. */
export const PageCards = createContext(false);

/** The inside edges of a card, by the width of the screen. */
export function useCardPadding() {
  const { width } = useWindowDimensions();
  const page = useContext(PageCards);
  return width < 640 ? { paddingVertical: 18, paddingHorizontal: 16 } : page ? { paddingVertical: 22, paddingHorizontal: 24 } : { paddingVertical: 20, paddingHorizontal: 22 };
}

/** Surface card: flat, with its title alone at the top. */
export function Card({ children, style, title, right }: {
  children: React.ReactNode; style?: ViewStyle; title?: string; right?: React.ReactNode;
}) {
  const t = useTheme();
  const pad = useCardPadding();
  return (
    <View style={[{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, gap: 12, ...t.page }, pad, style]}>
      {title ? (
        <View style={styles.row}>
          <T w={700} size={18} style={{ flex: 1 }} accessibilityRole="header">{title}</T>
          {right}
        </View>
      ) : null}
      {children}
    </View>
  );
}

export function H1({ children, style }: { children: React.ReactNode; style?: TextStyle }) {
  return <T w={800} size={26} style={style} accessibilityRole="header">{children}</T>;
}

export function Body({ children, style, muted, size }: { children: React.ReactNode; style?: TextStyle; muted?: boolean; size?: number }) {
  return <T size={size ?? 15} muted={muted} style={style}>{children}</T>;
}

export type ButtonKind = "primary" | "ghost" | "quiet" | "danger" | "hero" | "heroMain";

export function Button({ label, onPress, kind = "primary", busy, disabled, small, compact, icon, block, iconEnd }: {
  label: string; onPress: () => void; kind?: ButtonKind; busy?: boolean; disabled?: boolean; small?: boolean; icon?: IconName; block?: boolean;
  /** Beside a card's title: a little lower and narrower. */
  compact?: boolean;
  /** The icon after the label, as for "Next". */
  iconEnd?: boolean;
}) {
  const t = useTheme();
  const low = compact || (small && kind === "quiet") ? (compact ? 36 : 40) : small ? 42 : 48;
  const look = {
    primary: { bg: t.accent, fg: t.onAccent, border: t.accent },
    ghost: { bg: "transparent", fg: t.text, border: t.lineStrong },
    quiet: { bg: t.panel2, fg: t.text, border: t.panel2 },
    danger: { bg: "transparent", fg: t.expired, border: t.expired },
    // The two on the brief card.
    hero: { bg: "transparent", fg: t.onHero, border: t.heroMuted },
    heroMain: { bg: t.heroButton, fg: t.onHeroButton, border: t.heroButton },
  }[kind];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      aria-disabled={!!(disabled || busy)} aria-busy={!!busy}
      disabled={disabled || busy}
      onPress={onPress}
      // Never wider than its container: a long label wraps instead of running off a narrow card.
      // A small button looks lower than 44 px but takes taps over 44 px; the margin keeps the layout (audit U3).
      style={{ alignSelf: block ? "stretch" : "flex-start", maxWidth: "100%", minHeight: Math.max(44, low), marginVertical: Math.min(0, (low - 44) / 2), justifyContent: "center" }}
    >
      {({ pressed }) => (
        <View style={{
          backgroundColor: look.bg, borderColor: look.border, borderWidth: 1, borderRadius: t.radiusControl,
          minHeight: low, paddingHorizontal: compact ? 13 : small ? 18 : 24,
          opacity: disabled ? 0.45 : pressed ? 0.82 : 1,
          flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8,
        }}>
          {busy ? <ActivityIndicator size="small" color={look.fg} /> : icon && !iconEnd ? <Icon name={icon} size={small || compact ? 18 : 20} color={look.fg} /> : null}
          <T w={600} size={small || compact ? 14 : 15} color={look.fg} style={{ flexShrink: 1, textAlign: "center" }}>{label}</T>
          {!busy && icon && iconEnd ? <Icon name={icon} size={small ? 18 : 20} color={look.fg} /> : null}
        </View>
      )}
    </Pressable>
  );
}

/** The direction of everything inside a View: Arabic runs from the right. The web takes `dir`, the apps a style. */
export function mirrored(rtl: boolean): { dir?: string; style?: ViewStyle } {
  const direction = rtl ? "rtl" : "ltr";
  return Platform.OS === "web" ? { dir: direction } : { style: { direction } };
}

/** A 44 px touch area around a small icon or box (`visual` px), without moving the layout: the extra
 *  room is taken back with a negative margin. hitSlop does the same on Android but is ignored on the web
 *  (audit U3). */
export function tap(visual: number) {
  return { minWidth: 44, minHeight: 44, margin: -Math.round((44 - visual) / 2), alignItems: "center", justifyContent: "center" } as const;
}

/** An on/off switch with a 48 x 44 touch area (React Native's Switch is 40 x 20 on the web; audit U3).
 *  Same props as Switch; read out as a switch with its state. */
export function Toggle({ value, onValueChange, disabled, accessibilityLabel }: {
  value: boolean; onValueChange: (value: boolean) => void; disabled?: boolean; accessibilityLabel: string;
}) {
  const t = useTheme();
  return (
    <Pressable onPress={() => onValueChange(!value)} disabled={disabled} accessibilityRole="switch"
      aria-checked={value} aria-disabled={!!disabled} accessibilityLabel={accessibilityLabel}
      style={{ minWidth: 48, minHeight: 44, alignItems: "center", justifyContent: "center", opacity: disabled ? 0.45 : 1 }}>
      <View style={{ width: 46, height: 26, borderRadius: 13, padding: 3, backgroundColor: value ? t.accent : t.panel,
        borderWidth: 1, borderColor: value ? t.accent : t.lineStrong, alignItems: value ? "flex-end" : "flex-start" }}>
        <View style={{ width: 18, height: 18, borderRadius: 9, backgroundColor: value ? t.onAccent : t.muted }} />
      </View>
    </Pressable>
  );
}

/** An icon alone, with an accessible name and nothing behind it: 38 px wide in the layout, taps over 44. */
export function IconButton({ icon, label, onPress, active, badge }: { icon: IconName; label: string; onPress: () => void; active?: boolean; badge?: number }) {
  const t = useTheme();
  return (
    <Pressable ref={hoverTitle(label)} accessibilityRole="button" accessibilityLabel={label} onPress={onPress} hitSlop={4}
      style={({ pressed }) => ({ width: 44, height: 44, marginHorizontal: -3, borderRadius: t.radiusControl, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.8 : 1 })}>
      <Icon name={icon} size={20} color={active ? t.accent : t.text} />
      {badge ? (
        <View style={{ position: "absolute", top: -3, end: 0, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: t.expired, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 }}>
          <T w={800} size={11} color={t.onExpired} style={{ lineHeight: 14 }}>{badge}</T>
        </View>
      ) : null}
    </Pressable>
  );
}

/** Status in words, in its colour: the words carry it, colour is never the only cue. */
export function Status({ status, label, size = 13.5 }: { status: string; label: string; size?: number }) {
  const t = useTheme();
  return <T w={600} size={size} color={statusColor(t, status)}>{label}</T>;
}

/** A coloured word (status, permission level, AI), with an icon when it helps. */
export function Tag({ label, status, color, icon }: { label: string; status?: string; color?: string; icon?: IconName }) {
  const t = useTheme();
  const c = color ?? statusColor(t, status ?? "");
  return (
    <View style={[styles.row, { gap: 6, alignSelf: "flex-start" }]}>
      {icon ? <Icon name={icon} size={15} color={c} /> : null}
      <T w={600} size={13} color={c}>{label}</T>
    </View>
  );
}

export function Badge({ label, status, color }: { label: string; status?: string; color?: string }) {
  return <Tag label={label} status={status} color={color} />;
}

/** A plain-text choice; the one chosen has a green line under it. */
export function Chip({ label, onPress, selected }: { label: string; onPress: () => void; selected?: boolean }) {
  const t = useTheme();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" {...({ "aria-pressed": !!selected } as object)}
      style={{ minHeight: 44, marginVertical: -4, justifyContent: "center" }}>
      {({ pressed }) => (
        <View style={{
          borderBottomColor: selected ? t.accent : "transparent", borderBottomWidth: 2, marginEnd: 10, minHeight: 32, minWidth: 28,
          alignItems: "center", justifyContent: "center", opacity: pressed ? 0.8 : 1,
        }}>
          <T w={600} size={13.5} color={selected ? t.text : t.muted}>{label}</T>
        </View>
      )}
    </Pressable>
  );
}

/** A figure in its own box. `wide` is its share of the row. */
export function Metric({ value, label, wide = 1 }: { value: string | number; label: string; wide?: number }) {
  const t = useTheme();
  const phone = useWindowDimensions().width < 640;
  return (
    <View style={{ flexGrow: wide, flexShrink: 1, flexBasis: phone ? (wide > 1 ? "100%" : "40%") : 0, minWidth: 0, ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner,
      paddingVertical: phone ? 12 : 15, paddingHorizontal: phone ? 14 : 18, gap: 2 }}>
      <T w={700} size={22} style={{ fontSize: phone ? 19 : 22, lineHeight: phone ? 26 : 30 }}>{value}</T>
      <T size={13} muted>{label}</T>
    </View>
  );
}

export const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
});
