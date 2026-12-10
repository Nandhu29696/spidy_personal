// Shared pieces for the Phase 2 screens: data loading, the undo toast, text
// fields, segment tabs, the inline one-tap confirm and money formatting.
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, TextInput, useWindowDimensions, View } from "react-native";

import { useI18n } from "../i18n";
import type { SpidyClient, UndoRef } from "../lib";
import { Button, Icon, IconButton, IconName, styles, T, useFont, useTheme } from "../ui";

// ---------------------------------------------------------------- data

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const value = await load();
      if (alive.current) {
        setData(value);
        setError(null);
      }
    } catch (e: any) {
      if (alive.current) setError(e?.message ?? "Failed");
    } finally {
      if (alive.current) setLoading(false);
    }
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    alive.current = true;
    reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export const money = (n: number | null | undefined) =>
  n == null ? "" : `AED ${n.toLocaleString("en-US", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;

export function thisMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function todayIso(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// ---------------------------------------------------------------- undo toast

interface ToastState { text: string; undo?: () => Promise<void> }
const ToastCtx = createContext<(t: ToastState) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

/** Shows short confirmations; L1 changes carry a 24-hour Undo (§10). */
export function ToastHost({ children }: { children: React.ReactNode }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const show = useCallback((next: ToastState) => {
    setToast(next);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setToast(null), 9000);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {toast ? (
        <View pointerEvents="box-none" style={{ position: "absolute", start: 0, end: 0, bottom: 86, alignItems: "center", paddingHorizontal: 16 }}>
          <View accessibilityLiveRegion="polite" style={[styles.row, {
            backgroundColor: t.raised, borderColor: t.lineStrong, borderWidth: 1, borderRadius: 16, paddingVertical: 10,
            paddingHorizontal: 14, maxWidth: 560, width: "100%", gap: 12,
          }]}>
            <Icon name="check-circle" size={19} color={t.ok} />
            <T size={14} style={{ flex: 1 }}>{toast.text}</T>
            {toast.undo ? (
              <Button small kind="ghost" icon="undo" label={tr("undo.undo")} onPress={async () => {
                const undo = toast.undo!;
                setToast(null);
                await undo();
              }} />
            ) : null}
          </View>
        </View>
      ) : null}
    </ToastCtx.Provider>
  );
}

/** Undo helper bound to one household. */
export function useUndo(client: SpidyClient, hid: string | undefined, after: () => void) {
  const toast = useToast();
  const { t: tr } = useI18n();
  return useCallback((text: string, ref: UndoRef | null) => {
    toast({
      text,
      undo: ref && hid ? async () => {
        await client.send("POST", `/households/${hid}/undo`, ref);
        toast({ text: tr("undo.done") });
        after();
      } : undefined,
    });
  }, [client, hid, after, toast, tr]);
}

// ---------------------------------------------------------------- bell

interface BellState { unread: number; pending: number; open: () => void }
const BellCtx = createContext<BellState | null>(null);
export const BellProvider = BellCtx.Provider;

/** The bell in each screen's header (opens Screen 16). The badge counts unread
 * notifications and approvals waiting, since both live on that screen. */
export function Bell() {
  const bell = useContext(BellCtx);
  const { t: tr } = useI18n();
  if (!bell) return null;
  const count = bell.unread + bell.pending;
  return (
    <IconButton icon={count ? "notifications-active" : "notifications-none"} badge={count || undefined} onPress={bell.open}
      label={count ? tr("notif.bellUnread", { n: count }) : tr("notif.bell")} />
  );
}

// ---------------------------------------------------------------- layout

export function useWide() {
  const { width } = useWindowDimensions();
  return { width, wide: width >= 900, narrow: width < 640 };
}

export function Screen({ title, subtitle, right, children }: {
  title: string; subtitle?: string; right?: React.ReactNode; children: React.ReactNode;
}) {
  const t = useTheme();
  const { wide } = useWide();
  return (
    <ScrollView style={{ flex: 1, backgroundColor: t.bg }}
      contentContainerStyle={{ padding: wide ? 32 : 16, paddingTop: wide ? 28 : 20, paddingBottom: 120, gap: 16, maxWidth: 1240, width: "100%", alignSelf: "center" }}>
      <View style={[styles.row, { flexWrap: "wrap", gap: 12 }]}>
        <View style={{ flex: 1, minWidth: 200, gap: 2 }}>
          <T w={800} size={wide ? 30 : 26} accessibilityRole="header">{title}</T>
          {subtitle ? <T size={14} muted>{subtitle}</T> : null}
        </View>
        {right}
        <Bell />
      </View>
      {children}
    </ScrollView>
  );
}

export function Segments<K extends string>({ value, options, onChange }: {
  value: K; options: { key: K; label: string; icon?: IconName; count?: number }[]; onChange: (k: K) => void;
}) {
  const t = useTheme();
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable key={o.key} onPress={() => onChange(o.key)} accessibilityRole="tab" accessibilityState={{ selected: on }}
            style={({ pressed }) => [styles.row, {
              gap: 6, borderRadius: 999, paddingHorizontal: 14, minHeight: 40, borderWidth: 1,
              borderColor: on ? t.accent : t.line, backgroundColor: on ? t.accentTint : pressed ? t.panel2 : t.panel,
            }]}>
            {o.icon ? <Icon name={o.icon} size={17} color={on ? t.accent : t.muted} /> : null}
            <T w={700} size={13} color={on ? t.accent : t.text}>{o.label}</T>
            {o.count != null ? <T w={700} size={12} muted>{o.count}</T> : null}
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

export function Field({ label, value, onChange, placeholder, keyboard, multiline, ltr, testId, onSubmit }: {
  label: string; value: string; onChange: (v: string) => void; placeholder?: string;
  keyboard?: "default" | "decimal-pad" | "phone-pad" | "numbers-and-punctuation"; multiline?: boolean; ltr?: boolean; testId?: string;
  onSubmit?: () => void;
}) {
  const t = useTheme();
  const font = useFont();
  const { rtl } = useI18n();
  return (
    <View style={{ gap: 4, flexGrow: 1, minWidth: 160 }}>
      <T w={700} size={12} muted>{label}</T>
      <TextInput value={value} onChangeText={onChange} placeholder={placeholder} placeholderTextColor={t.muted}
        keyboardType={keyboard ?? "default"} multiline={multiline} accessibilityLabel={label} onSubmitEditing={onSubmit}
        style={{
          backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: 14, color: t.text, fontSize: 15,
          paddingHorizontal: 14, paddingVertical: 10, minHeight: multiline ? 72 : 44, ...font(500), outlineStyle: "none",
          textAlign: ltr ? "left" : rtl ? "right" : "left", writingDirection: ltr ? "ltr" : undefined,
        } as any} />
    </View>
  );
}

/** The in-app one-tap confirm for an L2 change made from a form. */
export function ConfirmInline({ text, onConfirm, onCancel, busy }: { text: string; onConfirm: () => void; onCancel: () => void; busy?: boolean }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View style={{ borderColor: t.violet, borderWidth: 1, backgroundColor: t.violetTint, borderRadius: 16, padding: 12, gap: 10 }}>
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <Icon name="touch-app" size={18} color={t.violet} />
        <T size={14} style={{ flex: 1 }}>{text}</T>
      </View>
      <View style={styles.wrap}>
        <Button small icon="check" label={tr("approval.confirm")} onPress={onConfirm} busy={busy} />
        <Button small kind="ghost" label={tr("approval.notNow")} onPress={onCancel} disabled={busy} />
      </View>
    </View>
  );
}

export function Empty({ icon, text }: { icon: IconName; text: string }) {
  const t = useTheme();
  return (
    <View style={[styles.row, { paddingVertical: 14, gap: 10 }]}>
      <Icon name={icon} size={20} color={t.muted} />
      <T size={14} muted style={{ flex: 1 }}>{text}</T>
    </View>
  );
}

export function ErrorLine({ text }: { text: string | null }) {
  const t = useTheme();
  return text ? <T size={13} color={t.expired} accessibilityLiveRegion="polite">{text}</T> : null;
}

/** A row in a list: leading icon or avatar, text block, trailing content. */
export function Row({ lead, title, sub, trail, onPress, first, testId }: {
  lead?: React.ReactNode; title: string; sub?: string; trail?: React.ReactNode; onPress?: () => void; first?: boolean; testId?: string;
}) {
  const t = useTheme();
  const body = (
    <View style={[styles.row, { gap: 12, paddingVertical: 11, borderTopWidth: first ? 0 : 1, borderTopColor: t.line }]}>
      {lead}
      <View style={{ flex: 1, gap: 2 }}>
        <T w={600} size={15}>{title}</T>
        {sub ? <T size={13} muted>{sub}</T> : null}
      </View>
      {trail}
    </View>
  );
  return onPress ? (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={testId ?? title}>{body}</Pressable>
  ) : body;
}
