import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextStyle, View, ViewStyle } from "react-native";

import { statusColor, useTheme } from "./theme";

export function Card({ children, style, title, right }: { children: React.ReactNode; style?: ViewStyle; title?: string; right?: React.ReactNode }) {
  const t = useTheme();
  return (
    <View style={[{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, padding: 16, gap: 10 }, style]}>
      {title ? (
        <View style={styles.row}>
          <Text style={{ color: t.muted, fontSize: 12, fontWeight: "700", letterSpacing: 1.2, textTransform: "uppercase", flex: 1 }}>{title}</Text>
          {right}
        </View>
      ) : null}
      {children}
    </View>
  );
}

export function H1({ children, style }: { children: React.ReactNode; style?: TextStyle }) {
  const t = useTheme();
  return <Text style={[{ color: t.text, fontSize: 24, fontWeight: "800" }, style]}>{children}</Text>;
}

export function Body({ children, style, muted, size }: { children: React.ReactNode; style?: TextStyle; muted?: boolean; size?: number }) {
  const t = useTheme();
  return <Text style={[{ color: muted ? t.muted : t.text, fontSize: size ?? (t.product === "personal" ? 16 : 14), lineHeight: (size ?? 15) * 1.45 }, style]}>{children}</Text>;
}

export function Button({ label, onPress, kind = "primary", busy, disabled, small }: { label: string; onPress: () => void; kind?: "primary" | "ghost" | "danger"; busy?: boolean; disabled?: boolean; small?: boolean }) {
  const t = useTheme();
  const bg = kind === "primary" ? t.accent : kind === "danger" ? "transparent" : t.panel2;
  const fg = kind === "primary" ? t.onAccent : kind === "danger" ? t.expired : t.text;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled || busy}
      onPress={onPress}
      style={({ pressed }) => ({
        backgroundColor: bg, borderColor: kind === "danger" ? t.expired : kind === "primary" ? t.accent : t.line, borderWidth: 1,
        borderRadius: 10, paddingVertical: small ? 6 : 11, paddingHorizontal: small ? 12 : 18, opacity: disabled ? 0.45 : pressed ? 0.8 : 1,
        flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8,
      })}
    >
      {busy ? <ActivityIndicator size="small" color={fg} /> : null}
      <Text style={{ color: fg, fontWeight: "700", fontSize: small ? 13 : 15 }}>{label}</Text>
    </Pressable>
  );
}

export function Badge({ label, status, color }: { label: string; status?: string; color?: string }) {
  const t = useTheme();
  const c = color ?? statusColor(t, status ?? "");
  return (
    <View style={{ borderColor: c, borderWidth: 1, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 3, alignSelf: "flex-start" }}>
      <Text style={{ color: c, fontSize: 12, fontWeight: "700" }}>{label}</Text>
    </View>
  );
}

export function Chip({ label, onPress }: { label: string; onPress: () => void }) {
  const t = useTheme();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => ({ borderColor: t.line, borderWidth: 1, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 7, backgroundColor: pressed ? t.panel2 : "transparent" })}>
      <Text style={{ color: t.text, fontSize: 13 }}>{label}</Text>
    </Pressable>
  );
}

export function Metric({ value, label }: { value: string | number; label: string }) {
  const t = useTheme();
  return (
    <View style={{ flexGrow: 1, flexBasis: 120, backgroundColor: t.panel2, borderRadius: 12, padding: 12 }}>
      <Text style={{ color: t.text, fontSize: 22, fontWeight: "800" }}>{value}</Text>
      <Text style={{ color: t.muted, fontSize: 12 }}>{label}</Text>
    </View>
  );
}

export const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
});
