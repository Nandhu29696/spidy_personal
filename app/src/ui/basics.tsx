import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, TextStyle, View, ViewStyle } from "react-native";

import { Icon, IconName } from "./icon";
import { T } from "./text";
import { statusColor, statusTint, useTheme } from "./theme";

/** Surface card. `title` + optional `icon` render the card head from the design. */
export function Card({ children, style, title, icon, right }: {
  children: React.ReactNode; style?: ViewStyle; title?: string; icon?: IconName; right?: React.ReactNode;
}) {
  const t = useTheme();
  return (
    <View style={[{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, padding: 18, gap: 12 }, style]}>
      {title ? (
        <View style={styles.row}>
          {icon ? (
            <View style={{ width: 34, height: 34, borderRadius: 12, backgroundColor: t.accentTint, alignItems: "center", justifyContent: "center" }}>
              <Icon name={icon} size={19} color={t.accent} />
            </View>
          ) : null}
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

export type ButtonKind = "primary" | "ghost" | "quiet" | "danger" | "hero";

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
    hero: { bg: "transparent", fg: t.text, border: t.heroMuted },
  }[kind];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!(disabled || busy), busy: !!busy }}
      disabled={disabled || busy}
      onPress={onPress}
      style={({ pressed }) => ({
        backgroundColor: look.bg, borderColor: look.border, borderWidth: 1, borderRadius: 999,
        minHeight: small ? 36 : 48, paddingHorizontal: small ? 14 : 20,
        opacity: disabled ? 0.45 : pressed ? 0.82 : 1, alignSelf: block ? "stretch" : "flex-start",
        flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8,
      })}
    >
      {busy ? <ActivityIndicator size="small" color={look.fg} /> : icon && !iconEnd ? <Icon name={icon} size={small ? 17 : 20} color={look.fg} /> : null}
      <T w={700} size={small ? 13 : 15} color={look.fg}>{label}</T>
      {!busy && icon && iconEnd ? <Icon name={icon} size={small ? 17 : 20} color={look.fg} /> : null}
    </Pressable>
  );
}

/** Round icon-only button with an accessible name. */
export function IconButton({ icon, label, onPress, active, badge }: { icon: IconName; label: string; onPress: () => void; active?: boolean; badge?: number }) {
  const t = useTheme();
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} hitSlop={4}
      style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, backgroundColor: active ? t.accentTint : t.panel2, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.8 : 1 })}>
      <Icon name={icon} size={21} color={active ? t.accent : t.text} />
      {badge ? (
        <View style={{ position: "absolute", top: 4, end: 4, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: t.expired, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 }}>
          <T w={800} size={11} color={t.bg} style={{ lineHeight: 14 }}>{badge}</T>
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
    <View style={[styles.row, { gap: 6 }]}>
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
    <View style={[styles.row, { gap: 6, backgroundColor: tint ?? statusTint(t, status ?? ""), borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, alignSelf: "flex-start" }]}>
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
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: !!selected }}
      style={({ pressed }) => ({
        borderColor: selected ? t.accent : t.line, borderWidth: 1, borderRadius: 999, paddingHorizontal: 14, minHeight: 36, justifyContent: "center",
        backgroundColor: selected ? t.accentTint : pressed ? t.panel2 : t.panel,
      })}>
      <T w={600} size={13} color={selected ? t.accent : t.text}>{label}</T>
    </Pressable>
  );
}

export function Metric({ value, label }: { value: string | number; label: string }) {
  const t = useTheme();
  return (
    <View style={{ flexGrow: 1, flexBasis: 120, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12 }}>
      <T w={800} size={22}>{value}</T>
      <T size={12} muted>{label}</T>
    </View>
  );
}

export const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
});
