import React from "react";
import { useWindowDimensions, View } from "react-native";

import { isArabic, Piece, replyBlocks } from "../lib/reply";
import { T } from "./text";
import { useTheme } from "./theme";

/** SPIDY's answer, laid out to be read: lists get a number or dot of their own, and each item's name stands out. */
export function Reply({ text, size = 15 }: { text: string; size?: number }) {
  const t = useTheme();
  const narrow = useWindowDimensions().width < 640;
  const blocks = replyBlocks(text);
  // By the reply's own language: Arabic reads from the right, with the numbers on the right, on an English screen too.
  const rtl = isArabic(text);
  const line = { lineHeight: Math.round(size * (rtl ? 1.65 : 1.55)), textAlign: rtl ? "right" : "left", writingDirection: rtl ? "rtl" : "ltr" } as const;
  const words = (all: Piece[]) => all.map((p, k) => (p.bold ? <T key={k} w={700} size={size} style={line}>{p.text}</T> : p.text));
  return (
    <View style={{ gap: 8, direction: rtl ? "rtl" : "ltr" }}>
      {blocks.map((b, k) => (b.kind === "check" ? (
        <View key={k} testID={`check-${b.status}`} style={{ flexDirection: narrow ? "column" : "row", gap: narrow ? 4 : 12, paddingTop: 9, paddingBottom: 2, borderTopWidth: 1, borderTopColor: t.line }}>
          <T w={600} size={13.5} color={b.status === "blocked" ? t.expired : t.due} style={narrow ? undefined : { width: 82 }}>{b.word}</T>
          <View style={narrow ? undefined : { flex: 1 }}>
            <T w={600} size={15}>{b.mark}</T>
            <T size={13} muted style={{ textAlign: line.textAlign, writingDirection: line.writingDirection }}>{words(b.pieces)}</T>
          </View>
        </View>
      ) : b.kind === "item" && b.mark !== "•" ? (
        <View key={k} style={{ flexDirection: "row", gap: 10 }}>
          <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: t.panel2, alignItems: "center", justifyContent: "center" }}>
            <T w={700} size={12}>{b.mark?.replace(".", "")}</T>
          </View>
          <T size={size} style={[line, { flex: 1 }]}>{words(b.pieces)}</T>
        </View>
      ) : b.kind === "item" ? (
        <View key={k} style={{ flexDirection: "row", gap: 8 }}>
          <T w={700} size={size} muted style={[line, { minWidth: 12 }]}>{b.mark}</T>
          <T size={size} style={[line, { flex: 1 }]}>{words(b.pieces)}</T>
        </View>
      ) : (
        <T key={k} size={b.kind === "heading" ? size + 1 : size} style={blocks[k - 1]?.kind === "check" ? [line, { borderTopWidth: 1, borderTopColor: t.line, paddingTop: 11 }] : line} accessibilityRole={b.kind === "heading" ? "header" : undefined}>{words(b.pieces)}</T>
      )))}
    </View>
  );
}
