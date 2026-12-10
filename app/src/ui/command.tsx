import { useI18n } from "../i18n";
import React, { useState } from "react";
import { Pressable, ScrollView, TextInput, View } from "react-native";

import { Chip, styles } from "./basics";
import { Icon } from "./icon";
import { T, useFont } from "./text";
import { useTheme } from "./theme";

export function CommandBar({ onSubmit, busy, suggestions = [], placeholder, onMic, listening }: {
  onSubmit: (text: string) => void; busy?: boolean; suggestions?: string[]; placeholder?: string;
  onMic?: () => void; listening?: boolean;
}) {
  const t = useTheme();
  const font = useFont();
  const { t: tr, rtl } = useI18n();
  const [text, setText] = useState("");
  const send = (value: string) => {
    if (!value.trim() || busy) return;
    onSubmit(value.trim());
    setText("");
  };
  return (
    <View style={{ gap: 12 }}>
      <View style={[styles.row, { backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: 18, paddingStart: 16, paddingEnd: 6, paddingVertical: 6 }]}>
        <TextInput
          value={text}
          onChangeText={setText}
          onSubmitEditing={() => send(text)}
          placeholder={placeholder ?? tr("ask.placeholder")}
          placeholderTextColor={t.muted}
          editable={!busy}
          returnKeyType="send"
          accessibilityLabel={tr("ask.label")}
          style={{ flex: 1, minWidth: 0, color: t.text, fontSize: 16, paddingVertical: 10, textAlign: rtl ? "right" : "left", ...font(500), outlineStyle: "none" } as any}
        />
        {onMic ? (
          <Pressable onPress={onMic} accessibilityRole="button" accessibilityLabel={listening ? tr("ask.listening") : tr("ask.mic")}
            style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: listening ? t.expired : t.raised }}>
            <Icon name={listening ? "graphic-eq" : "mic"} size={21} color={listening ? t.bg : t.text} />
          </Pressable>
        ) : null}
        <Pressable onPress={() => send(text)} disabled={busy} accessibilityRole="button" accessibilityLabel={tr("ask.run")}
          style={{ backgroundColor: t.accent, borderRadius: 999, paddingHorizontal: 18, minHeight: 44, justifyContent: "center", opacity: busy ? 0.55 : 1 }}>
          <T w={800} size={14} color={t.onAccent}>{busy ? tr("ask.working") : tr("ask.run")}</T>
        </Pressable>
      </View>
      {suggestions.length ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {suggestions.map((s) => (
            <Chip key={s} label={s} onPress={() => send(s)} />
          ))}
        </ScrollView>
      ) : null}
    </View>
  );
}
