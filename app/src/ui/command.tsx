import { useI18n } from "../i18n";
import React, { useEffect, useId, useRef, useState } from "react";
import { Platform, Pressable, ScrollView, TextInput, View } from "react-native";

import { Chip, IconButton, styles } from "./basics";
import { hoverTitle } from "./hover";
import { Icon } from "./icon";
import { T, useFont } from "./text";
import { useTheme } from "./theme";

/** Questions to tap, in one row. Each is never wider than the row, and arrows bring the next or the one before. */
function Ideas({ ideas, onPick }: { ideas: string[]; onPick: (idea: string) => void }) {
  const { t: tr, rtl } = useI18n();
  const row = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const widths = useRef<Record<string, number>>({});
  const [room, setRoom] = useState(0);
  const [full, setFull] = useState(0);
  const [at, setAt] = useState(0);
  const more = room > 0 && full > room + 2;
  const go = (way: 1 | -1) => {
    // How far each question is from the start of the row, from the widths before it (the same in Arabic).
    const far = ideas.map((_, k) => ideas.slice(0, k).reduce((sum, s) => sum + (widths.current[s] ?? 0) + 8, 0));
    const to = way > 0 ? far.find((d) => d > at + 4) ?? at : [...far].reverse().find((d) => d < at - 4) ?? 0;
    row.current?.scrollTo({ x: rtl && Platform.OS === "web" ? -to : to, animated: true });
  };
  return (
    <View style={[styles.row, { gap: 8 }]}>
      <ScrollView testID="ideas" ref={row} horizontal showsHorizontalScrollIndicator={false} style={{ flex: 1 }} contentContainerStyle={{ gap: 8, paddingVertical: 4, alignItems: "center" }}
        onLayout={(e) => setRoom(e.nativeEvent.layout.width)} onContentSizeChange={(w) => setFull(w)}
        scrollEventThrottle={50} onScroll={(e) => setAt(Math.abs(e.nativeEvent.contentOffset.x))}>
        {ideas.map((s) => (
          <View key={s} style={room ? { maxWidth: room } : undefined} onLayout={(e) => { widths.current[s] = e.nativeEvent.layout.width; }}>
            <Chip label={s} onPress={() => onPick(s)} />
          </View>
        ))}
      </ScrollView>
      {more ? (
        <View testID="idea-arrows" style={[styles.row, { gap: 4 }]}>
          <IconButton small icon={rtl ? "chevron-right" : "chevron-left"} label={tr("ask.ideaBack")} disabled={at <= 4} onPress={() => go(-1)} />
          <IconButton small icon={rtl ? "chevron-left" : "chevron-right"} label={tr("ask.ideaNext")} disabled={at + room >= full - 4} onPress={() => go(1)} />
        </View>
      ) : null}
    </View>
  );
}

export function CommandBar({ onSubmit, busy, suggestions = [], placeholder, onMic, listening, disabledNote, talk, send: sendLook, leading, emptyText, draft }: {
  onSubmit: (text: string) => void; busy?: boolean; suggestions?: string[]; placeholder?: string;
  onMic?: () => void; listening?: boolean;
  /** When set, the bar cannot send and says why (offline: "Chat needs a connection."). */
  disabledNote?: string;
  /** Chat's "Talk live" button, inside the box. */
  talk?: { label: string; onPress: () => void };
  /** Chat's Send button in place of "Run"; `compact` (phones) shows icons only. */
  send?: { label: string; compact?: boolean };
  /** Before the text, e.g. Chat's + button. */
  leading?: React.ReactNode;
  /** Sent when the box is empty, e.g. a question about the attached files. */
  emptyText?: string;
  /** Puts these words in the box and the cursor after them; a new object does it again. */
  draft?: { text: string } | null;
}) {
  const id = useId();
  const t = useTheme();
  const font = useFont();
  const { t: tr, rtl } = useI18n();
  const [text, setText] = useState("");
  const off = !!disabledNote;
  const input = useRef<any>(null);
  useEffect(() => {
    if (!draft) return;
    setText(draft.text);
    input.current?.focus();
  }, [draft]);
  const send = (typed: string) => {
    const value = typed.trim() || emptyText || "";
    if (!value || busy || off) return;
    onSubmit(value);
    setText("");
  };
  return (
    <View style={{ gap: 12 }}>
      <View style={[styles.row, { backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusControl, paddingStart: leading ? 8 : 16, paddingEnd: 8, paddingVertical: 8 }]}>
        {leading}
        <TextInput
          ref={input}
          id={id}
          // An empty box follows the app's language, so a hint with "SPIDY" in it reads in the right order.
          {...({ dir: text ? "auto" : rtl ? "rtl" : "ltr" } as object)}
          value={text}
          onChangeText={setText}
          onSubmitEditing={() => send(text)}
          placeholder={placeholder ?? tr("ask.placeholder")}
          placeholderTextColor={t.muted}
          editable={!busy && !off}
          returnKeyType="send"
          accessibilityLabel={tr("ask.label")}
          style={{ flex: 1, minWidth: 0, minHeight: 44, color: t.text, fontSize: 16, paddingVertical: 8, textAlign: rtl ? "right" : "left", ...font(500), outlineStyle: "none" } as any}
        />
        {onMic && !off ? (
          <Pressable ref={hoverTitle(listening ? tr("ask.listening") : tr("ask.mic"))} onPress={onMic} accessibilityRole="button" accessibilityLabel={listening ? tr("ask.listening") : tr("ask.mic")}
            style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: listening ? t.expired : t.raised }}>
            <Icon name={listening ? "graphic-eq" : "mic"} size={21} color={listening ? t.bg : t.text} />
          </Pressable>
        ) : null}
        {talk && !off ? (
          <Pressable ref={hoverTitle(talk.label)} onPress={talk.onPress} disabled={busy} accessibilityRole="button" accessibilityLabel={talk.label}
            aria-disabled={busy}
            style={[styles.row, { gap: 8, minWidth: 44, minHeight: 44, borderRadius: 999, justifyContent: "center", backgroundColor: t.accentTint,
              paddingHorizontal: sendLook?.compact ? 0 : 16, opacity: busy ? 0.55 : 1 }]}>
            <Icon name="graphic-eq" size={19} color={t.accent} />
            {sendLook?.compact ? null : <T w={700} size={14} color={t.accent}>{talk.label}</T>}
          </Pressable>
        ) : null}
        {sendLook ? (
          <Pressable ref={hoverTitle(sendLook.label)} onPress={() => send(text)} disabled={busy || off} accessibilityRole="button"
            accessibilityLabel={sendLook.label} aria-disabled={busy || off}
            style={[styles.row, { gap: 8, minWidth: 44, minHeight: 44, borderRadius: 999, justifyContent: "center", backgroundColor: t.accent,
              paddingHorizontal: sendLook.compact ? 0 : 16, opacity: busy || off ? 0.55 : 1 }]}>
            {sendLook.compact ? null : <T w={800} size={14} color={t.onAccent}>{busy ? tr("ask.working") : sendLook.label}</T>}
            <View style={{ transform: [{ scaleX: rtl ? -1 : 1 }] }}><Icon name="send" size={18} color={t.onAccent} /></View>
          </Pressable>
        ) : (
          <Pressable onPress={() => send(text)} disabled={busy || off} accessibilityRole="button" accessibilityLabel={tr("ask.run")}
            aria-disabled={busy || off}
            style={{ backgroundColor: t.accent, borderRadius: 999, paddingHorizontal: 16, minHeight: 44, justifyContent: "center", opacity: busy || off ? 0.55 : 1 }}>
            <T w={800} size={14} color={t.onAccent}>{busy ? tr("ask.working") : tr("ask.run")}</T>
          </Pressable>
        )}
      </View>
      {off ? <T size={13} muted accessibilityLiveRegion="polite">{disabledNote}</T> : null}
      {suggestions.length && !off ? (
        <Ideas ideas={suggestions} onPick={send} />
      ) : null}
    </View>
  );
}
