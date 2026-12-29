import React from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { Piece, replyBlocks } from "../lib/reply";
import { T } from "./text";
import { useTheme } from "./theme";

/** SPIDY's answer, laid out to be read: lists get a number or dot of their own, and each item's name stands out. */
export function Reply({ text, size = 15 }: { text: string; size?: number }) {
  const t = useTheme();
  const { rtl } = useI18n();
  const line = { lineHeight: Math.round(size * (rtl ? 1.65 : 1.55)) };
  const words = (all: Piece[]) => all.map((p, k) => (p.bold ? <T key={k} w={700} size={size} style={line}>{p.text}</T> : p.text));
  return (
    <View style={{ gap: 10 }}>
      {replyBlocks(text).map((b, k) => (b.kind === "item" ? (
        <View key={k} style={{ flexDirection: "row", gap: 8 }}>
          <T w={700} size={size} color={t.accent} style={[line, { minWidth: b.mark === "•" ? 12 : 22 }]}>{b.mark}</T>
          <T size={size} style={[line, { flex: 1 }]}>{words(b.pieces)}</T>
        </View>
      ) : (
        <T key={k} size={size} style={line} accessibilityRole={b.kind === "heading" ? "header" : undefined}>{words(b.pieces)}</T>
      )))}
    </View>
  );
}
