import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, TextStyle, View, ViewStyle } from "react-native";

import { hoverTitle } from "./hover";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { statusColor, statusTint, useTheme } from "./theme";

/** Surface card. `title` + optional `icon` render the card head from the design. */
export function Card({ children, style, title, icon, right }: {
  children: React.ReactNode; style?: ViewStyle; title?: string; icon?: IconName; right?: React.ReactNode;
}) {
  const t = useTheme();
  return (
    <View style={[{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, padding: 16, gap: 12 }, t.card, style]}>
      {title ? (
        <View style={styles.row}>
          {icon ? <Icon name={icon} size={20} color={t.muted} /> : null}
          <T w={800} size={17} style={{ flex: 1 }} accessibilityRole="header">{title}</T>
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

export function Button({ label, onPress, kind = "primary", busy, disabled, small, icon, block, iconEnd }: {
  label: string; onPress: () => void; kind?: ButtonKind; busy?: boolean; disabled?: boolean; small?: boolean; icon?: IconName; block?: boolean;
  /** The icon after the label, as for "Next". */
  iconEnd?: boolean;
}) {
  const t = useTheme();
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
      // A small button looks 36 px tall but takes taps over 44 px; the margin keeps the layout (audit U3).
      style={{ alignSelf: block ? "stretch" : "flex-start", maxWidth: "100%", minHeight: small ? 44 : 48, marginVertical: small ? -4 : 0, justifyContent: "center" }}
    >
      {({ pressed }) => (
        <View style={{
          backgroundColor: look.bg, borderColor: look.border, borderWidth: 1, borderRadius: 999,
          minHeight: small ? 36 : 48, paddingHorizontal: small ? 16 : 24,
          opacity: disabled ? 0.45 : pressed ? 0.82 : 1,
          flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8,
        }}>
          {busy ? <ActivityIndicator size="small" color={look.fg} /> : icon && !iconEnd ? <Icon name={icon} size={small ? 17 : 20} color={look.fg} /> : null}
          <T w={700} size={small ? 13 : 15} color={look.fg} style={{ flexShrink: 1, textAlign: "center" }}>{label}</T>
          {!busy && icon && iconEnd ? <Icon name={icon} size={small ? 17 : 20} color={look.fg} /> : null}
        </View>
      )}
    </Pressable>
  );
}

/** Round icon-only button with an accessible name. */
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
      <View style={{ width: 42, height: 24, borderRadius: 12, padding: 3, backgroundColor: value ? t.accent : t.panel2,
        borderWidth: 1, borderColor: value ? t.accent : t.lineStrong, alignItems: value ? "flex-end" : "flex-start" }}>
        <View style={{ width: 16, height: 16, borderRadius: 8, backgroundColor: value ? t.bg : t.muted }} />
      </View>
    </Pressable>
  );
}

export function IconButton({ icon, label, onPress, active, badge, small, disabled }: { disabled?: boolean; icon: IconName; label: string; onPress: () => void; active?: boolean; badge?: number; /** For a mouse; the touch area stays 44. */ small?: boolean }) {
  const t = useTheme();
  return (
    <Pressable ref={hoverTitle(label)} accessibilityRole="button" accessibilityLabel={label} onPress={onPress} disabled={disabled} aria-disabled={disabled} hitSlop={4}
      style={({ pressed }) => ({ width: small ? 36 : 44, height: small ? 36 : 44, borderRadius: 22, backgroundColor: active ? t.accentTint : t.panel2, alignItems: "center", justifyContent: "center", opacity: disabled ? 0.4 : pressed ? 0.8 : 1 })}>
      <Icon name={icon} size={small ? 19 : 21} color={active ? t.accent : t.text} />
      {badge ? (
        <View style={{ position: "absolute", top: 4, end: 4, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: t.expired, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 }}>
          <T w={800} size={11} color={t.onExpired} style={{ lineHeight: 14 }}>{badge}</T>
        </View>
      ) : null}
    </Pressable>
  );
}

/** Status text with a dot: colour is never the only cue, the words carry it. */
export function Status({ status, label, size = 13 }: { status: string; label: string; size?: number }) {
  const t = useTheme();
  const c = statusColor(t, status);
  return (
    <View style={[styles.row, { gap: 8 }]}>
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c }} />
      <T w={status === "ok" ? 500 : 700} size={size} color={status === "ok" ? t.muted : c}>{label}</T>
    </View>
  );
}

/** Pill tag on a tinted background (status, permission level, AI). */
export function Tag({ label, status, color, tint, icon }: { label: string; status?: string; color?: string; tint?: string; icon?: IconName }) {
  const t = useTheme();
  const c = color ?? statusColor(t, status ?? "");
  return (
    <View style={[styles.row, { gap: 8, backgroundColor: tint ?? statusTint(t, status ?? ""), borderRadius: 999, paddingHorizontal: 8, paddingVertical: 4, alignSelf: "flex-start" }]}>
      {icon ? <Icon name={icon} size={15} color={c} /> : null}
      <T w={700} size={12} color={c}>{label}</T>
    </View>
  );
}

export function Badge({ label, status, color }: { label: string; status?: string; color?: string }) {
  return <Tag label={label} status={status} color={color} />;
}

export function Chip({ label, onPress, selected }: { label: string; onPress: () => void; selected?: boolean }) {
  const t = useTheme();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" {...({ "aria-pressed": !!selected } as object)}
      style={{ minHeight: 44, marginVertical: -4, justifyContent: "center" }}>
      {({ pressed }) => (
        <View style={{
          borderColor: selected ? t.accent : t.line, borderWidth: 1, borderRadius: 24, paddingHorizontal: 16, paddingVertical: 4, minHeight: 36, minWidth: 44,
          alignItems: "center", justifyContent: "center",
          backgroundColor: selected ? t.accentTint : pressed ? t.panel2 : t.panel,
        }}>
          <T w={600} size={13} color={selected ? t.accent : t.text}>{label}</T>
        </View>
      )}
    </Pressable>
  );
}

export function Metric({ value, label }: { value: string | number; label: string }) {
  const t = useTheme();
  return (
    <View style={{ flexGrow: 1, flexBasis: 120, ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12 }}>
      <T w={800} size={22}>{value}</T>
      <T size={12} muted>{label}</T>
    </View>
  );
}

export const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
});
