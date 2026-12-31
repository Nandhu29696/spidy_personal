import { useI18n } from "../i18n";
import React, { useEffect, useId, useRef, useState } from "react";
import { Pressable, TextInput, View } from "react-native";

import { styles } from "./basics";
import { hoverTitle } from "./hover";
import { Icon, IconName } from "./icon";
import { T, useFont } from "./text";
import { useTheme } from "./theme";

export function CommandBar({ onSubmit, busy, suggestions = [], placeholder, onMic, listening, disabledNote, talk, send: sendLook, leading, emptyText, draft, foot, tight, fill }: {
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
  /** Under the suggestions, e.g. the note about the AI agent. */
  foot?: React.ReactNode;
  /** Less height, for a wide screen: a lower box, and two questions before "More questions". */
  tight?: boolean;
  /** Every question shows, and the rows share the height of the card. */
  fill?: boolean;
  /** Puts these words in the box and the cursor after them; a new object does it again. */
  draft?: { text: string } | null;
}) {
  const id = useId();
  const t = useTheme();
  const font = useFont();
  const { t: tr, rtl } = useI18n();
  const [text, setText] = useState("");
  const [all, setAll] = useState(false);
  const off = !!disabledNote;
  const shown = fill ? suggestions.length : tight ? 2 : 3;
  const tall = tight ? 40 : 44;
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
    <View style={[{ gap: tight ? 6 : 12 }, fill ? { flexGrow: 1 } : null]}>
      <View style={[styles.row, { backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusControl, paddingStart: leading ? 6 : 14, paddingEnd: tight ? 4 : 6, paddingVertical: tight ? 4 : 6 }]}>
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
          style={{ flex: 1, minWidth: 0, minHeight: tall, color: t.text, fontSize: 15, paddingVertical: 6, textAlign: rtl ? "right" : "left", ...font(500), outlineStyle: "none" } as any}
        />
        {onMic && !off ? (
          <Pressable ref={hoverTitle(listening ? tr("ask.listening") : tr("ask.mic"))} onPress={onMic} accessibilityRole="button" accessibilityLabel={listening ? tr("ask.listening") : tr("ask.mic")}
            style={{ width: 44, height: tall, marginHorizontal: -3, borderRadius: t.radiusControl, alignItems: "center", justifyContent: "center", backgroundColor: listening ? t.expired : "transparent" }}>
            <Icon name={listening ? "graphic-eq" : "mic"} size={21} color={listening ? t.onExpired : t.text} />
          </Pressable>
        ) : null}
        {talk && !off ? (
          <Pressable ref={hoverTitle(talk.label)} onPress={talk.onPress} disabled={busy} accessibilityRole="button" accessibilityLabel={talk.label}
            aria-disabled={busy}
            style={[styles.row, { gap: 8, minWidth: 44, minHeight: 44, borderRadius: t.radiusControl, justifyContent: "center", borderWidth: 1, borderColor: t.accent,
              paddingHorizontal: sendLook?.compact ? 0 : 16, opacity: busy ? 0.55 : 1 }]}>
            <Icon name="graphic-eq" size={19} color={t.accent} />
            {sendLook?.compact ? null : <T w={600} size={14} color={t.accent}>{talk.label}</T>}
          </Pressable>
        ) : null}
        {sendLook ? (
          <Pressable ref={hoverTitle(sendLook.label)} onPress={() => send(text)} disabled={busy || off} accessibilityRole="button"
            accessibilityLabel={sendLook.label} aria-disabled={busy || off}
            style={[styles.row, { gap: 8, minWidth: 44, minHeight: 44, borderRadius: t.radiusControl, justifyContent: "center", backgroundColor: t.accent,
              paddingHorizontal: sendLook.compact ? 0 : 16, opacity: busy || off ? 0.55 : 1 }]}>
            {sendLook.compact ? null : <T w={600} size={14} color={t.onAccent}>{busy ? tr("ask.working") : sendLook.label}</T>}
            <View style={{ transform: [{ scaleX: rtl ? -1 : 1 }] }}><Icon name="send" size={18} color={t.onAccent} /></View>
          </Pressable>
        ) : (
          <Pressable onPress={() => send(text)} disabled={busy || off} accessibilityRole="button" accessibilityLabel={tr("ask.run")}
            aria-disabled={busy || off}
            style={{ backgroundColor: t.accent, borderRadius: t.radiusControl, paddingHorizontal: 16, minHeight: tall, justifyContent: "center", opacity: busy || off ? 0.55 : 1 }}>
            <T w={600} size={14} color={t.onAccent}>{busy ? tr("ask.working") : tr("ask.run")}</T>
          </Pressable>
        )}
      </View>
      {off ? <T size={13} muted accessibilityLiveRegion="polite">{disabledNote}</T> : null}
      {suggestions.length && !off ? (
        <View style={fill ? { flexGrow: 1 } : undefined}>
          {(all ? suggestions : suggestions.slice(0, shown)).map((q) => (
            <Question key={q} label={q} tight={tight} fill={fill} icon="arrow-forward" onPress={() => send(q)} />
          ))}
          {suggestions.length > shown ? (
            <Question label={tr(all ? "ask.fewer" : "ask.more")} icon={all ? "expand-less" : "expand-more"} muted tight={tight} open={all} onPress={() => setAll(!all)} />
          ) : null}
        </View>
      ) : null}
      {foot}
    </View>
  );
}

/** One suggested question: a row with a thin line under it. `open` is for the row that shows the rest. */
function Question({ label, icon, onPress, muted, open, tight, fill }: { label: string; icon: IconName; onPress: () => void; muted?: boolean; open?: boolean; tight?: boolean; fill?: boolean }) {
  const t = useTheme();
  const { rtl } = useI18n();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} aria-expanded={open}
      style={({ pressed }) => [styles.row, { gap: 12, minHeight: tight ? 36 : 44, paddingVertical: tight ? 6 : 10, borderBottomWidth: 1, borderBottomColor: t.line, opacity: pressed ? 0.8 : 1 }, fill ? { flexGrow: 1 } : null]}>
      <T w={500} size={14} muted={muted} style={{ flex: 1 }}>{label}</T>
      <View style={{ transform: [{ scaleX: rtl && icon === "arrow-forward" ? -1 : 1 }] }}><Icon name={icon} size={18} color={t.muted} /></View>
    </Pressable>
  );
}
