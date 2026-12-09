import React, { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";

import { Chip, styles } from "./basics";
import { useTheme } from "./theme";

export function CommandBar({ onSubmit, busy, suggestions = [], placeholder, onMic, listening }: {
  onSubmit: (text: string) => void; busy?: boolean; suggestions?: string[]; placeholder?: string;
  onMic?: () => void; listening?: boolean;
}) {
  const t = useTheme();
  const [text, setText] = useState("");
  const send = (value: string) => {
    if (!value.trim() || busy) return;
    onSubmit(value.trim());
    setText("");
  };
  return (
    <View style={{ gap: 10 }}>
      <View style={[styles.row, { backgroundColor: t.panel2, borderColor: t.line, borderWidth: 1, borderRadius: 14, paddingLeft: 14, paddingRight: 6, paddingVertical: 6 }]}>
        <TextInput
          value={text}
          onChangeText={setText}
          onSubmitEditing={() => send(text)}
          placeholder={placeholder ?? "Give SPIDY a task…"}
          placeholderTextColor={t.muted}
          editable={!busy}
          returnKeyType="send"
          accessibilityLabel="Task for SPIDY"
          style={{ flex: 1, color: t.text, fontSize: t.product === "personal" ? 17 : 15, paddingVertical: 8, outlineStyle: "none" } as any}
        />
        {onMic ? (
          <Pressable onPress={onMic} accessibilityLabel={listening ? "Listening" : "Speak a task"} style={{ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: listening ? t.expired : t.panel }}>
            <Text style={{ fontSize: 18 }}>{listening ? "●" : "🎙"}</Text>
          </Pressable>
        ) : null}
        <Pressable onPress={() => send(text)} disabled={busy} accessibilityLabel="Run task" style={{ backgroundColor: t.accent, borderRadius: 10, paddingHorizontal: 16, paddingVertical: 10, opacity: busy ? 0.5 : 1 }}>
          <Text style={{ color: t.onAccent, fontWeight: "800" }}>{busy ? "Working…" : "Run"}</Text>
        </Pressable>
      </View>
      {suggestions.length ? (
        <View style={styles.wrap}>
          {suggestions.map((s) => (
            <Chip key={s} label={s} onPress={() => send(s)} />
          ))}
        </View>
      ) : null}
    </View>
  );
}
