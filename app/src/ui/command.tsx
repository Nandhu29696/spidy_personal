import { useI18n } from "../i18n";
import React, { useState } from "react";
import { Pressable, ScrollView, TextInput, View } from "react-native";

import { Chip, styles } from "./basics";
import { hoverTitle } from "./hover";
import { Icon } from "./icon";
import { T, useFont } from "./text";
import { useTheme } from "./theme";

export function CommandBar({ onSubmit, busy, suggestions = [], placeholder, onMic, listening, disabledNote }: {
  onSubmit: (text: string) => void; busy?: boolean; suggestions?: string[]; placeholder?: string;
  onMic?: () => void; listening?: boolean;
  /** When set, the bar cannot send and says why (offline: "Chat needs a connection."). */
  disabledNote?: string;
}) {
  const t = useTheme();
  const font = useFont();
  const { t: tr, rtl } = useI18n();
  const [text, setText] = useState("");
  const off = !!disabledNote;
  const send = (value: string) => {
    if (!value.trim() || busy || off) return;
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
          editable={!busy && !off}
          returnKeyType="send"
          accessibilityLabel={tr("ask.label")}
          style={{ flex: 1, minWidth: 0, minHeight: 44, color: t.text, fontSize: 16, paddingVertical: 10, textAlign: rtl ? "right" : "left", ...font(500), outlineStyle: "none" } as any}
        />
        {onMic && !off ? (
          <Pressable ref={hoverTitle(listening ? tr("ask.listening") : tr("ask.mic"))} onPress={onMic} accessibilityRole="button" accessibilityLabel={listening ? tr("ask.listening") : tr("ask.mic")}
            style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: listening ? t.expired : t.raised }}>
            <Icon name={listening ? "graphic-eq" : "mic"} size={21} color={listening ? t.bg : t.text} />
          </Pressable>
        ) : null}
        <Pressable onPress={() => send(text)} disabled={busy || off} accessibilityRole="button" accessibilityLabel={tr("ask.run")}
          aria-disabled={busy || off}
          style={{ backgroundColor: t.accent, borderRadius: 999, paddingHorizontal: 18, minHeight: 44, justifyContent: "center", opacity: busy || off ? 0.55 : 1 }}>
          <T w={800} size={14} color={t.onAccent}>{busy ? tr("ask.working") : tr("ask.run")}</T>
        </Pressable>
      </View>
      {off ? <T size={13} muted accessibilityLiveRegion="polite">{disabledNote}</T> : null}
      {suggestions.length && !off ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {suggestions.map((s) => (
            <Chip key={s} label={s} onPress={() => send(s)} />
          ))}
        </ScrollView>
      ) : null}
    </View>
  );
}
