// Shared pieces for the Phase 2 screens: data loading, the undo toast, text
// fields, segment tabs, the inline one-tap confirm and money formatting.
import React, { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { Modal, Platform, Pressable, ScrollView, TextInput, useWindowDimensions, View } from "react-native";

import { useI18n } from "../i18n";
import { uaeClock, useSession, type SpidyClient, type UndoRef } from "../lib";
import { Button, Icon, IconButton, IconName, Logo, mirrored, NIGHT_READY, PageCards, styles, T, useAppearance, useFont, useTheme } from "../ui";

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
  return uaeClock().slice(0, 7);
}

export function todayIso(offsetDays = 0): string {
  return uaeClock(new Date(Date.now() + offsetDays * 86400000)).slice(0, 10);
}

// ---------------------------------------------------------------- undo toast

interface ToastState { text: string; undo?: () => Promise<void>; failed?: boolean }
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
            ...t.card, backgroundColor: t.raised, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusInner, paddingVertical: 8,
            paddingHorizontal: 16, maxWidth: 560, width: "100%", gap: 12,
          }]}>
            <Icon name={toast.failed ? "error-outline" : "check-circle"} size={19} color={toast.failed ? t.expired : t.ok} />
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

/** Day or Night, in every header: the moon changes to Night, the sun to Day. */
export function ThemeSwitch() {
  const { mode, setMode } = useAppearance();
  const { t: tr } = useI18n();
  if (!NIGHT_READY) return null;
  const next = mode === "day" ? "night" : "day";
  return <IconButton icon={next === "night" ? "dark-mode" : "light-mode"} label={tr(`theme.to.${next}`)} onPress={() => setMode(next)} />;
}

/** The top of every screen: its title (`children`) with the bell, the language and signing out on the same line.
 * On a phone the logo stands beside them and the title is below. `extra` goes before the bell. */
export function TopBar({ extra, children }: { extra?: React.ReactNode; children: React.ReactNode }) {
  const { t: tr, toggle } = useI18n();
  const { signOut } = useSession();
  const { wide } = useWide();
  const { width } = useWindowDimensions();
  const controls = (
    <View style={[styles.row, { gap: 8 }]}>
      {extra}
      <ThemeSwitch />
      <Bell />
      <Pressable onPress={toggle} accessibilityRole="button" accessibilityLabel={tr("lang.other")}
        style={({ pressed }) => ({ minWidth: 44, height: 44, marginHorizontal: -3, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.8 : 1 })}>
        <T w={600} size={13}>{tr("lang.other")}</T>
      </Pressable>
      <IconButton icon="logout" label={tr("home.signOut")} onPress={() => void signOut()} />
    </View>
  );
  // On a wide screen the robot is already above the menu at the side, so the title has the line's start.
  if (wide) return <View style={[styles.row, { gap: 16, alignItems: "flex-start" }]}><View style={{ flex: 1 }}>{children}</View>{controls}</View>;
  return (
    <View style={{ gap: 16 }}>
      <View style={[styles.row, { gap: 10, minHeight: 44 }]}>
        <Logo size={44} />
        {width < 340 && extra ? null : <T w={700} size={15} style={{ flex: 1, letterSpacing: 0.5, writingDirection: "ltr" }}>SPIDY</T>}
        <View style={{ marginStart: "auto" }}>{controls}</View>
      </View>
      <View>{children}</View>
    </View>
  );
}

/** A form in a pop-up: centred over the screen, closed with the X, Escape or a press outside. */
export function Popup({ title, icon, onClose, children }: { title: string; icon?: IconName; onClose: () => void; children: React.ReactNode }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  useEffect(() => {
    if (Platform.OS !== "web" || typeof document === "undefined") return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      <View {...mirrored(rtl)} style={[mirrored(rtl).style, { flex: 1, alignItems: "center", justifyContent: "center", padding: 16 }]}>
        <Pressable onPress={onClose} accessible={false} {...({ tabIndex: -1, "aria-hidden": true } as any)}
          style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, backgroundColor: t.scrim }} />
        <View testID="popup" accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true, "aria-label": title } as any)}
          style={{ width: 560, maxWidth: "100%", maxHeight: "92%", ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong }}>
          <View style={[styles.row, { gap: 8, padding: 16, paddingBottom: 8 }]}>
            {icon ? <Icon name={icon} size={20} color={t.muted} /> : null}
            <T w={800} size={18} style={{ flex: 1 }} accessibilityRole="header">{title}</T>
            <IconButton icon="close" label={tr("sheet.close")} onPress={onClose} />
          </View>
          {/* The title stays put; a thin bar shows only when the rest is too long to fit. */}
          <ScrollView keyboardShouldPersistTaps="handled" persistentScrollbar
            style={[{ flexShrink: 1, marginBottom: 16 }, Platform.OS === "web" ? ({ scrollbarWidth: "thin", scrollbarColor: `${t.muted} transparent` } as any) : null]}
            contentContainerStyle={{ paddingHorizontal: 16, paddingTop: 4, gap: 12 }}>
            {children}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

/** A screen's title and subtitle under the bar, with room for its own buttons. */
export function TitleRow({ title, subtitle, right }: { title: string; subtitle?: string; right?: React.ReactNode }) {
  const { wide } = useWide();
  return (
    <View style={[styles.row, { flexWrap: "wrap", gap: 12 }]}>
      <View style={{ flex: 1, minWidth: 200, gap: 2 }}>
        <T w={700} size={32} style={{ lineHeight: wide ? 38 : 30, letterSpacing: -0.4 }} accessibilityRole="header">{title}</T>
        {subtitle ? <T size={13} muted>{subtitle}</T> : null}
      </View>
      {right}
    </View>
  );
}

/** The page of a list that is showing: back to page 1 whenever `reset` changes. */
export function usePaged<X>(items: X[], size: number, reset: unknown[] = []) {
  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), reset); // eslint-disable-line react-hooks/exhaustive-deps
  const pages = Math.max(1, Math.ceil(items.length / size));
  const at = Math.min(page, pages - 1);
  return { items: items.slice(at * size, at * size + size), at, pages, size, total: items.length, setPage };
}

/** Previous, the page numbers, Next, and "1–6 of 16"; nothing when one page is enough. On a phone the two are arrows. */
export function Pager({ paged }: { paged: { at: number; pages: number; size: number; total: number; items: unknown[]; setPage: (n: number) => void } }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const { narrow } = useWide();
  const { at, pages, size, total, setPage } = paged;
  if (pages <= 1) return null;
  const step = (to: number, label: string, icon: IconName) => {
    const off = to < 0 || to >= pages;
    return (
      <Pressable onPress={() => setPage(to)} disabled={off} accessibilityRole="button" accessibilityLabel={label} aria-disabled={off}
        style={{ minWidth: 44, height: 44, paddingHorizontal: narrow ? 0 : 12, alignItems: "center", justifyContent: "center", opacity: off ? 0.5 : 1 }}>
        {narrow ? <Icon name={icon} size={20} color={t.text} /> : <T w={600} size={14} muted={off}>{label}</T>}
      </Pressable>
    );
  };
  return (
    <View style={[styles.row, { gap: narrow ? 0 : 4, flexWrap: "wrap" }]} accessibilityRole="toolbar" accessibilityLabel={tr("vault.pages")}>
      {step(at - 1, tr("vault.prev"), rtl ? "chevron-right" : "chevron-left")}
      {Array.from({ length: pages }, (_, k) => (
        <Pressable key={k} onPress={() => setPage(k)} accessibilityRole="button"
          accessibilityLabel={tr("vault.pageOf", { n: k + 1, of: pages })} {...({ "aria-current": k === at ? "page" : undefined } as object)}
          style={{ minWidth: 44, height: 44, alignItems: "center", justifyContent: "center" }}>
          <View style={{ minWidth: 38, height: 38, borderRadius: t.radiusControl, alignItems: "center", justifyContent: "center", backgroundColor: k === at ? t.accentTint : "transparent" }}>
            <T w={600} size={14} color={k === at ? t.accent : undefined}>{k + 1}</T>
          </View>
        </Pressable>
      ))}
      {step(at + 1, tr("vault.next"), rtl ? "chevron-left" : "chevron-right")}
      <T size={narrow ? 12 : 13} muted style={{ marginStart: "auto" }}>
        {tr("vault.range", { from: at * size + 1, to: at * size + paged.items.length, of: total })}
      </T>
    </View>
  );
}

export function useWide() {
  const { width } = useWindowDimensions();
  return { width, wide: width >= 900, narrow: width < 640, broad: width >= BROAD };
}

/** From this width the page uses the room of a large screen: Home has three columns, and Chat a wider one. */
export const BROAD = 1600;
/** How wide a page's content grows; it stays in the middle of the space beside the side menu. */
export const CONTENT = 2080;
/** The least space at a page's sides: from 24 to 48 up to a 1440 px screen, 64 on a larger one. */
export const sidePadding = (width: number) => width > 1440 ? 64 : Math.max(24, Math.round(width / 30));

/** The page's edges, the space between its cards, and how wide it grows. */
export const pageStyle = (wide: boolean, width: number) => ({
  paddingHorizontal: wide ? sidePadding(width) : 16, paddingTop: wide ? 22 : 16, paddingBottom: wide ? 32 : 24, gap: wide ? 16 : 12,
  maxWidth: CONTENT + 2 * sidePadding(width), width: "100%", alignSelf: "center",
} as const);

export function Screen({ title, subtitle, right, children, hideBar }: {
  title: string; subtitle?: string; right?: React.ReactNode; children: React.ReactNode;
  /** No scrollbar, for a page made to fit the window; a small window can still scroll it. */
  hideBar?: boolean;
}) {
  const t = useTheme();
  const { wide, width } = useWide();
  return (
    <ScrollView showsVerticalScrollIndicator={!hideBar} style={{ flex: 1, backgroundColor: t.bg }}
      contentContainerStyle={pageStyle(wide, width)}>
      <TopBar><TitleRow title={title} subtitle={subtitle} right={right} /></TopBar>
      <PageCards.Provider value={true}>{children}</PageCards.Provider>
    </ScrollView>
  );
}

/** Tabs: plain words with a 2 px green line under the chosen one. `filter` is the smaller kind above a list. */
export function Segments<K extends string>({ value, options, onChange, filter }: {
  value: K; options: { key: K; label: string; icon?: IconName; count?: number }[]; onChange: (k: K) => void; filter?: boolean;
}) {
  const t = useTheme();
  const { narrow } = useWide();
  return (
    <View accessibilityRole="tablist" style={{ flexDirection: "row", flexWrap: "wrap", columnGap: filter ? (narrow ? 18 : 24) : narrow ? 0 : 26,
      ...(filter ? null : { borderBottomWidth: 1, borderBottomColor: t.line }) }}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable key={o.key} onPress={() => onChange(o.key)} accessibilityRole="tab" aria-selected={on}
            style={({ pressed }) => ({ minWidth: filter ? undefined : 44, minHeight: 44, flexGrow: !filter && narrow ? 1 : undefined, flexBasis: !filter && narrow ? 0 : undefined,
              marginBottom: filter ? 0 : -1, justifyContent: "center", opacity: pressed ? 0.8 : 1 })}>
            {/* A phone shares its width between the tabs, each with its icon above the word. */}
            <View style={{ flexDirection: !filter && narrow ? "column" : "row", alignItems: "center", gap: narrow && !filter ? 4 : 8, minHeight: filter ? 34 : 44, justifyContent: "center",
              paddingVertical: !filter && narrow ? 8 : 0, borderBottomWidth: 2, borderBottomColor: on ? t.accent : "transparent" }}>
              {o.icon ? <Icon name={o.icon} size={19} color={on ? t.text : t.muted} /> : null}
              <T w={600} size={filter ? 13.5 : narrow && options.length > 4 ? 12.5 : 15} numberOfLines={1} color={on ? t.text : t.muted}>{o.label}</T>
              {o.count != null ? <T w={500} size={13.5} muted>{o.count}</T> : null}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Field({ label, value, onChange, placeholder, keyboard, multiline, ltr, testId, onSubmit, icon }: {
  label: string; value: string; onChange: (v: string) => void; placeholder?: string;
  keyboard?: "default" | "decimal-pad" | "phone-pad" | "numbers-and-punctuation"; multiline?: boolean; ltr?: boolean; testId?: string;
  onSubmit?: () => void;
  /** A search box: this icon inside it, and its label only read out. */
  icon?: IconName;
}) {
  const t = useTheme();
  const font = useFont();
  const { rtl } = useI18n();
  const id = useId();
  return (
    <View style={{ gap: 4, flexGrow: 1, minWidth: 160 }}>
      {icon ? <View style={{ position: "absolute", start: 14, top: 0, bottom: 0, zIndex: 1, justifyContent: "center", pointerEvents: "none" }}><Icon name={icon} size={20} color={t.muted} /></View>
        : <T w={600} size={13} muted>{label}</T>}
      <TextInput id={id} value={value} onChangeText={onChange} placeholder={placeholder} placeholderTextColor={t.muted}
        keyboardType={keyboard ?? "default"} multiline={multiline} accessibilityLabel={label} onSubmitEditing={onSubmit}
        style={{
          backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusControl, color: t.text, fontSize: icon ? 14.5 : 15,
          paddingStart: icon ? 40 : 16, paddingEnd: icon ? 8 : 16, paddingVertical: 8, minHeight: multiline ? 72 : icon ? 48 : 44, ...font(500), outlineStyle: "none",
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
    <View style={{ borderColor: t.muted, borderWidth: 1, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, gap: 8 }}>
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <Icon name="touch-app" size={18} color={t.muted} />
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
    <View style={[styles.row, { paddingVertical: 16, gap: 8 }]}>
      <Icon name={icon} size={20} color={t.muted} />
      <T size={14} muted style={{ flex: 1 }}>{text}</T>
    </View>
  );
}

/** Technical messages a person can't act on, as plain words: no connection, or a field the server could not read. */
export function plainError(text: string): "state.noConnection" | "state.checkDate" | "state.checkFields" | null {
  if (/failed to fetch|networkerror|load failed|network request failed/i.test(text)) return "state.noConnection";
  if (/valid (date|datetime|time)\b/i.test(text)) return "state.checkDate";
  if (/^[\w.]+: (Input should|String should|Value error|Field required)/.test(text)) return "state.checkFields";
  return null;
}

export function ErrorLine({ text }: { text: string | null }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  if (!text) return null;
  const plain = plainError(text);
  return <T size={13} color={t.expired} accessibilityLiveRegion="polite">{plain ? tr(plain) : text}</T>;
}

/** A row in a list: leading icon or avatar, text block, trailing content. */
export function Row({ lead, title, sub, trail, onPress, first, testId, near }: {
  lead?: React.ReactNode; title: string; sub?: string; trail?: React.ReactNode; onPress?: () => void; first?: boolean; testId?: string;
  /** The lead stands close to the words, as a tick box does. */
  near?: boolean;
}) {
  const t = useTheme();
  const { rtl } = useI18n();
  const body = (
    <View style={[styles.row, { gap: near ? 14 : 20, paddingVertical: near ? 12 : 13, borderTopWidth: first ? 0 : 1, borderTopColor: t.line }]}>
      {lead}
      <View style={{ flex: 1, minWidth: 0 }}>
        <T w={600} size={15} style={rtl ? undefined : { lineHeight: 20 }}>{title}</T>
        {sub ? <T size={13} muted>{sub}</T> : null}
      </View>
      {trail}
    </View>
  );
  return onPress ? (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={testId ?? title}>{body}</Pressable>
  ) : body;
}
