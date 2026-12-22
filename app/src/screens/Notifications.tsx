// Screen 16, Notifications (§19.19; ADR 0015). Three sections: "Needs your OK"
// (approvals waiting, with the time they run out; approvals that expired in
// the last day, greyed) and "Activity" (the notification feed, newest first,
// with filters), then "What SPIDY did": recent requests and how each ended
// (audit U2; lib/runs.ts). Document reminders are worded here from their structured
// subject, in the UI language, with the days counted from today. New
// notifications arrive live over the SSE stream where fetch can stream (web;
// ADR 0018); while the stream is down, and on Android, the feed is polled
// every 30 seconds instead, as the spec says. Push is not built.
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";

import { I18n, useI18n } from "../i18n";
import { parseTime, SpidyError, type AppNotification, type MemberOverview, type PendingAction, type SpidyClient } from "../lib";
import { actionSubject, ApprovalCard, ApprovalSheet, Button, Icon, IconButton, IconName, RecentRuns, Skeleton, styles, T, Tag, useTheme } from "../ui";
import { Empty, ErrorLine, Segments, useToast, useWide } from "./kit";
import type { Desk, Tab } from "./Shell";

const POLL_MS = 30000;
/** Waits before opening the stream again after it drops (the poll covers the gap). */
const RETRY_MS = [2000, 5000, 15000, 30000, 60000];
type Filter = "all" | AppNotification["category"];
const FILTERS: { key: Filter; icon: IconName }[] = [
  { key: "all", icon: "notifications" },
  { key: "documents", icon: "folder-shared" },
  { key: "family", icon: "family-restroom" },
  { key: "finance", icon: "account-balance-wallet" },
  { key: "system", icon: "settings" },
];
/** Where a notification's `link` opens in the app. */
const LINK_TAB: Record<string, Tab> = { "/plan": "plan", "/documents": "docs", "/money": "money", "/chat": "chat" };

// ---------------------------------------------------------------- feed

/** The household's notification feed: first page loaded, then kept current by
 * the live stream (or the poll while it is down); older pages on demand. */
export function useInbox(client: SpidyClient, hid: string | undefined, changes: number) {
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(false);
  const older = useRef(false); // once older pages are loaded, a refresh keeps them
  const streaming = useRef(false); // the poll pauses while the stream is open
  const lastId = useRef<string | undefined>(undefined); // Last-Event-ID for the next stream

  const refresh = useCallback(async () => {
    if (!hid) return;
    try {
      const page = await client.notifications(hid);
      setUnread(page.unread);
      setItems((cur) => {
        if (!older.current) return page.items;
        const head = new Set(page.items.map((n) => n.id));
        return [...page.items, ...cur.filter((n) => !head.has(n.id))];
      });
      if (!older.current) setCursor(page.next_cursor);
      setError(null);
    } catch (e: any) {
      setError(e?.message ?? "Failed");
    } finally {
      setLoading(false);
    }
  }, [client, hid]);

  useEffect(() => {
    older.current = false;
    refresh();
    const timer = setInterval(() => { if (!streaming.current) refresh(); }, POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  // The live stream (ADR 0018). It ends itself every few minutes and is opened
  // again at once; a drop is retried with back-off, and the poll above covers
  // the gap without a message. A stream opened with no Last-Event-ID reloads
  // the first page, so nothing that arrived between the two is missed.
  useEffect(() => {
    if (!hid || !client.canStream) return;
    let stopped = false;
    let tries = 0;
    let abort: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    lastId.current = undefined;
    const open = async () => {
      abort = new AbortController();
      const resume = lastId.current;
      let first = true;
      try {
        await client.streamNotifications(hid, (e, id) => {
          if (first) {
            first = false;
            tries = 0;
            streaming.current = true;
            setLive(true);
            if (!resume) refresh();
          }
          if (id) lastId.current = id;
          if (e.type === "unread") setUnread(e.data.unread);
          else if (e.type === "reset") refresh();
          else if (e.type === "notification") {
            const { household_id: _, ...n } = e.data;
            setItems((cur) => (cur.some((c) => c.id === n.id) ? cur : [n, ...cur]));
          }
        }, abort.signal, resume);
      } catch (e) {
        if (stopped) return;
        tries += 1;
        const code = e instanceof SpidyError ? e.code : undefined;
        const status = e instanceof SpidyError ? e.status : 0;
        if (code === "stream_unsupported" || status === 401 || status === 403 || status === 404) {
          streaming.current = false;
          setLive(false);
          return; // the poll carries on alone
        }
      }
      streaming.current = false;
      setLive(false);
      if (stopped) return;
      timer = setTimeout(open, tries ? RETRY_MS[Math.min(tries, RETRY_MS.length) - 1] : 0);
    };
    open();
    return () => {
      stopped = true;
      abort?.abort();
      clearTimeout(timer);
      streaming.current = false;
      setLive(false);
    };
  }, [client, hid, refresh]);

  // A saved document queues a fresh scan through the outbox (ADR 0012); look
  // again now and once more after the worker has had a moment to run it.
  useEffect(() => {
    if (!changes) return;
    refresh();
    const later = setTimeout(refresh, 8000);
    return () => clearTimeout(later);
  }, [changes, refresh]);

  const loadOlder = useCallback(async () => {
    if (!hid || !cursor) return;
    try {
      const page = await client.notifications(hid, { cursor });
      older.current = true;
      setItems((cur) => [...cur, ...page.items.filter((n) => !cur.some((c) => c.id === n.id))]);
      setCursor(page.next_cursor);
      setUnread(page.unread);
    } catch (e: any) {
      setError(e?.message ?? "Failed");
    }
  }, [client, hid, cursor]);

  const markRead = useCallback(async (n: AppNotification) => {
    if (n.read) return;
    setItems((cur) => cur.map((c) => (c.id === n.id ? { ...c, read: true } : c)));
    setUnread((u) => Math.max(0, u - 1));
    try {
      await client.markNotificationRead(n.id);
    } catch (e: any) {
      setError(e?.message ?? "Failed");
      refresh();
    }
  }, [client, refresh]);

  const markAll = useCallback(async () => {
    if (!hid) return;
    await client.markAllNotificationsRead(hid);
    setItems((cur) => cur.map((c) => ({ ...c, read: true })));
    setUnread(0);
  }, [client, hid]);

  return { items, unread, live, hasOlder: !!cursor, loading, error, refresh, loadOlder, markRead, markAll };
}

export type Inbox = ReturnType<typeof useInbox>;

// ---------------------------------------------------------------- wording

function daysUntil(iso: string, today: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  const [ty, tm, td] = today.split("-").map(Number);
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(ty, tm - 1, td)) / 86400000);
}

function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Title and body in the UI language. A document reminder and an accepted
 * invitation are worded from their subject; anything else, or a document
 * reminder for a member since removed, uses the server's English. */
export function wording(n: AppNotification, i: I18n, members: MemberOverview[], today: string): { title: string; body: string; server: boolean } {
  const s = n.subject;
  // Today's summary (ADR 0064): the title in the UI language; the brief and weather as the server wrote them.
  if (n.kind === "daily_summary") return { title: i.t("notif.summary"), body: n.body, server: true };
  if (s && "invitation_id" in s) {  // W71 (ADR 0033)
    const person = s.member_id ? members.find((m) => m.id === s.member_id) : undefined;
    const role = i.t(`household.roleAs.${s.role === "viewer" ? "viewer" : "adult"}`);
    return { title: i.t("notif.invite.title"),
      body: person ? i.t("notif.invite.bodyAs", { name: person.name, role }) : i.t("notif.invite.body", { role }), server: false };
  }
  const member = s ? members.find((m) => m.id === s.member_id) : undefined;
  if (!s || !member || !["expired", "urgent", "due"].includes(s.status)) return { title: n.title, body: n.body, server: true };
  return {
    title: i.t(`notif.stage.${s.status}`),
    body: i.t("notif.body", { name: member.name, doc: i.docLabel(s.doc_type), when: i.when(daysUntil(s.expiry_date, today)) }),
    server: false,
  };
}

export function ago(iso: string | null, i: I18n, now = Date.now()): string {
  if (!iso) return "";
  const at = Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  const mins = Math.max(0, Math.floor((now - at) / 60000));
  if (mins < 1) return i.t("notif.ago.now");
  if (mins < 60) return i.tn("notif.ago.minutes", mins);
  if (mins < 60 * 24) return i.tn("notif.ago.hours", Math.floor(mins / 60));
  return i.tn("notif.ago.days", Math.floor(mins / (60 * 24)));
}

const DeskCtx = createContext<Desk | null>(null);
const SEVERITY_ICON: Record<string, IconName> = { critical: "error", high: "warning", info: "event" };

function NotificationRow({ n, first, onOpen }: { n: AppNotification; first: boolean; onOpen: () => void }) {
  const t = useTheme();
  const i18n = useI18n();
  const desk = useContext(DeskCtx);
  const today = desk?.overview?.today ?? localToday();
  const w = wording(n, i18n, desk?.overview?.members ?? [], today);
  const color = n.severity === "critical" ? t.expired : n.severity === "high" ? t.due : t.accent;
  return (
    <Pressable onPress={onOpen} accessibilityRole="button"
      accessibilityLabel={`${n.read ? "" : `${i18n.t("notif.unread")}. `}${w.title}. ${w.body}`}
      style={({ pressed }) => [styles.row, {
        gap: 12, paddingVertical: 12, paddingHorizontal: 4, alignItems: "flex-start", opacity: pressed ? 0.8 : 1,
        borderTopWidth: first ? 0 : 1, borderTopColor: t.line,
      }]}>
      <Icon name={n.kind === "daily_summary" ? "today" : SEVERITY_ICON[n.severity] ?? "notifications"} size={20} color={color} />
      <View style={{ flex: 1, gap: 2 }}>
        <View style={[styles.row, { gap: 8 }]}>
          <T w={n.read ? 600 : 800} size={15} style={{ flex: 1 }}>{w.title}</T>
          <T size={12} muted>{ago(n.created_at, i18n)}</T>
        </View>
        <T size={13} muted style={w.server && i18n.rtl ? { writingDirection: "ltr", textAlign: "right" } : undefined}>{w.body}</T>
      </View>
      {n.read ? <View style={{ width: 8 }} /> : (
        <View accessibilityElementsHidden style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: t.accent, marginTop: 6 }} />
      )}
    </Pressable>
  );
}

// ---------------------------------------------------------------- panel


/** Screen 16. Compact: fills the screen. Expanded: a panel over the end side. */
/** An L3/L4 approval waiting: one row that opens the ApprovalSheet (§19.19). */
function ApprovalRow({ action, onOpen }: { action: PendingAction; onOpen: () => void }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const subject = action.tool_id === "prepare_renewal_pack" ? actionSubject(action) : undefined;
  const title = subject ? tr("approval.packFor", { name: subject }) : tr(`approval.tool.${action.tool_id}`);
  const expires = parseTime(action.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  return (
    <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={tr("sheet.open", { title })}
      style={({ pressed }) => ({ borderRadius: 16, borderWidth: 1, borderColor: t.accent, backgroundColor: t.panel, padding: 14, gap: 6,
        opacity: pressed ? 0.85 : 1 })}>
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        <Tag label={tr("approval.tag", { level: action.level })} color={t.accent} tint={t.accentTint} icon="verified-user" />
        <View style={{ flex: 1 }} />
        <Icon name="timer" size={16} />
        <T size={13} muted>{tr("approval.expires", { time: expires })}</T>
      </View>
      <View style={[styles.row, { gap: 8 }]}>
        <T w={800} size={15} style={{ flex: 1 }}>{title}</T>
        <Icon name={rtl ? "chevron-left" : "chevron-right"} size={22} color={t.muted} />
      </View>
      <T size={13} muted numberOfLines={2}>{action.spoken_summary}</T>
    </Pressable>
  );
}

export function NotificationsPanel({ desk, inbox, deviceNote, onClose, go }: {
  desk: Desk; inbox: Inbox; deviceNote?: string; onClose: () => void; go: (tab: Tab) => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const { wide } = useWide();
  const [filter, setFilter] = useState<Filter>("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** The L3/L4 approval open in the ApprovalSheet (C10). */
  const [sheet, setSheet] = useState<PendingAction | null>(null);
  const shown = filter === "all" ? inbox.items : inbox.items.filter((n) => n.category === filter);
  const count = (f: Filter) => (f === "all" ? inbox.items : inbox.items.filter((n) => n.category === f)).length;

  const open = (n: AppNotification) => {
    inbox.markRead(n);
    const tab = n.link ? LINK_TAB[n.link] : undefined;
    if (tab) {
      go(tab);
      onClose();
    }
  };
  const markAll = async () => {
    setBusy(true);
    setError(null);
    try {
      await inbox.markAll();
      toast({ text: tr("notif.markedAll") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  const waiting = desk.pending.length || desk.expired.length ? (
    <View style={{ gap: 12 }}>
      <T w={800} size={12} muted label>{tr("approval.section")}</T>
      {desk.pending.map((a) => (a.level >= 3 ? (
        <ApprovalRow key={a.id} action={a} onOpen={() => setSheet(a)} />
      ) : (
        <ApprovalCard key={a.id} action={a} busy={desk.busyAction === a.id} error={desk.errorFor(a.id)} deviceNote={deviceNote}
          onApprove={() => desk.decide(a, true)} onDecline={() => desk.decide(a, false)} />
      )))}
      {desk.expired.map((a) => (
        <View key={a.id} aria-disabled
          style={{ borderRadius: 16, borderWidth: 1, borderColor: t.line, backgroundColor: t.panel2, padding: 14, gap: 4, opacity: 0.6 }}>
          <T w={700} size={14}>{tr(`approval.tool.${a.tool_id}`)}</T>
          <T size={13} muted numberOfLines={2}>{a.spoken_summary}</T>
          <View style={[styles.row, { gap: 6 }]}>
            <Icon name="timer-off" size={16} color={t.muted} />
            <T size={13} muted style={{ flex: 1 }}>{tr("notif.expired")}</T>
          </View>
        </View>
      ))}
    </View>
  ) : null;

  const body = (
    <DeskCtx.Provider value={desk}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: wide ? 22 : 16, paddingTop: 20, paddingBottom: 120, gap: 16 }}>
        <View style={[styles.row, { gap: 10 }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <T w={800} size={wide ? 24 : 26} accessibilityRole="header">{tr("notif.title")}</T>
            <T size={13} muted>{tr("notif.subtitle")}</T>
          </View>
          <IconButton icon="close" label={tr("notif.close")} onPress={onClose} />
        </View>
        {waiting}
        <View style={{ gap: 10 }}>
          <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
            <T w={800} size={12} muted label style={{ flex: 1 }}>{tr("notif.activity")}</T>
            <Button small kind="ghost" icon="done-all" label={tr("notif.markAll")} disabled={!inbox.unread} busy={busy} onPress={markAll} />
          </View>
          <Segments value={filter} onChange={setFilter}
            options={FILTERS.map((f) => ({ key: f.key, icon: f.icon, label: tr(`notif.filter.${f.key}`), count: count(f.key) }))} />
          <ErrorLine text={inbox.error ?? error} />
          {inbox.loading && !inbox.items.length ? <Skeleton shape="rows" count={4} /> : null}
          {!inbox.loading && !shown.length ? (
            <Empty icon={filter === "all" ? "done-all" : "inbox"} text={filter === "all" && !waiting ? tr("notif.caughtUp") : tr("notif.nothingHere")} />
          ) : null}
          <View>
            {shown.map((n, k) => <NotificationRow key={n.id} n={n} first={k === 0} onOpen={() => open(n)} />)}
          </View>
          {inbox.hasOlder ? <Button small kind="ghost" icon="expand-more" label={tr("notif.older")} onPress={inbox.loadOlder} /> : null}
        </View>
        <View style={{ gap: 6 }}>
          <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
            <T w={800} size={12} muted label style={{ flex: 1, minWidth: 140 }}>{tr("runs.title")}</T>
            <Button small kind="quiet" icon="account-tree" label={tr("notif.log")} onPress={() => { go("chat"); onClose(); }} />
          </View>
          <T size={12} muted>{tr("runs.subtitle")}</T>
          <RecentRuns events={desk.audit} pending={desk.pending} onOpen={(r) => {
            desk.showRun(r.runId, r.linkedRuns).catch(() => {});
            desk.setRunState(r.status === "waiting" ? "waiting" : "done");
            go("chat");
            onClose();
          }} />
        </View>
        <T size={12} muted>{tr(inbox.live ? "notif.live" : "notif.polling")}</T>
      </ScrollView>
      {sheet ? (
        <ApprovalSheet action={sheet} wide={wide} deviceNote={deviceNote} error={desk.errorFor(sheet.id)} onClose={() => setSheet(null)}
          decide={(approve, onStep) => desk.decide(sheet, approve, onStep)} />
      ) : null}
    </DeskCtx.Provider>
  );

  if (!wide) return <View style={{ flex: 1, backgroundColor: t.bg }}>{body}</View>;
  return (
    <View style={{ position: "absolute", top: 0, bottom: 0, start: 0, end: 0 }}>
      <Pressable onPress={onClose} accessibilityLabel={tr("notif.close")}
        style={{ position: "absolute", top: 0, bottom: 0, start: 0, end: 0, backgroundColor: "rgba(0,0,0,0.45)" }} />
      <View accessibilityViewIsModal
        style={{ position: "absolute", top: 0, bottom: 0, end: 0, width: 480, maxWidth: "100%", backgroundColor: t.bg, borderStartWidth: 1, borderStartColor: t.lineStrong }}>
        {body}
      </View>
    </View>
  );
}
