// Navigation for the Phase 2 app: a rail on wide screens (web, tablets), a
// bottom bar on phones. Approvals waiting for this device are shown above
// every screen, as a line that opens the approval, so an L2 confirm or an L3 approval is never hidden.
import React, { useEffect, useRef, useState } from "react";
import { Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import { parseTime, uaeClock, type PendingAction, type useDesk } from "../lib";
import { actionSubject, ApprovalSheet, Button, Icon, IconName, OfflineBanner, Logo, mirrored, styles, T, Tag, useTheme } from "../ui";
import { useWide } from "./kit";

export type Tab = "home" | "chat" | "docs" | "plan" | "money" | "more";
export type Desk = ReturnType<typeof useDesk>;

const TABS: { key: Tab; icon: IconName }[] = [
  { key: "home", icon: "home" },
  { key: "chat", icon: "forum" },
  { key: "docs", icon: "folder-shared" },
  { key: "plan", icon: "checklist" },
  { key: "money", icon: "account-balance-wallet" },
  { key: "more", icon: "tune" },
];

function NavItem({ tab, icon, on, rail, badge, onPress }: {
  tab: Tab; icon: IconName; on: boolean; rail: boolean; badge?: number; onPress: () => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const { width } = useWide();
  return (
    <Pressable onPress={onPress} accessibilityRole="tab" aria-selected={on} accessibilityLabel={tr(`nav.${tab}`)}
      style={({ pressed }) => ({
        alignItems: "center", justifyContent: "center", gap: 4, borderRadius: t.radiusControl, opacity: pressed ? 0.8 : 1,
        paddingVertical: rail ? 9 : 0, minWidth: 44, minHeight: 44, width: rail ? 76 : undefined,
        backgroundColor: on && rail ? t.accentTint : "transparent",
      })}>
      <View>
        <Icon name={icon} size={22} color={on ? t.accent : t.muted} />
        {badge ? (
          <View style={{ position: "absolute", top: -4, end: -8, minWidth: 16, height: 16, borderRadius: 8, backgroundColor: t.expired, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 }}>
            <T w={800} size={10} color={t.onExpired} style={{ lineHeight: 13 }}>{badge}</T>
          </View>
        ) : null}
      </View>
      {/* Six tabs share a phone's width: on the smallest the labels are a point smaller, so "Documents" fits (audit U3). */}
      <T w={600} size={rail ? 12 : width < 360 ? 10 : 11.5} color={on ? t.accent : t.muted} numberOfLines={1}>{tr(`nav.${tab}`)}</T>
    </Pressable>
  );
}

/** Approvals waiting, above every screen but Home and Chat (which place their own): one line each, so the page itself
 *  stays in view. The line opens the same pop-up as Chat. One asked for on this screen opens by itself. */
export function Approvals({ desk, deviceNote }: { desk: Desk; deviceNote?: string }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const { wide } = useWide();
  const [sheet, setSheet] = useState<PendingAction | null>(null);
  const seen = useRef(new Set(desk.pending.map((a) => a.id)));
  useEffect(() => {
    const fresh = desk.pending.filter((a) => !seen.current.has(a.id));
    fresh.forEach((a) => seen.current.add(a.id));
    if (fresh.length) setSheet((open) => open ?? fresh[0]);
  }, [desk.pending]);
  if (!desk.pending.length && !sheet) return null;
  return (
    <View style={{ gap: 8 }}>
      {desk.pending.map((a) => {
        const subject = a.tool_id === "prepare_renewal_pack" ? actionSubject(a) : undefined;
        const title = subject ? tr("approval.packFor", { name: subject }) : tr(`approval.tool.${a.tool_id}`);
        return (
          <View key={a.id} testID="approval-line" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8, borderRadius: t.radius,
            borderWidth: 1, borderColor: t.lineStrong, backgroundColor: t.panel, paddingVertical: 8, paddingHorizontal: 16 }}>
            <View><Tag label={tr("approval.tag")} color={t.text} icon="verified-user" /></View>
            <T w={700} size={15} style={{ flexGrow: 1, flexShrink: 1 }}>{title}</T>
            <T size={13} muted>{tr("approval.expires", { time: uaeClock(parseTime(a.expires_at)).slice(11) })}</T>
            <Button label={tr("caught.review")} compact icon="verified-user" onPress={() => setSheet(a)} />
          </View>
        );
      })}
      {sheet ? (
        <ApprovalSheet action={sheet} wide={wide} deviceNote={deviceNote} error={desk.errorFor(sheet.id)} onClose={() => setSheet(null)}
          decide={(approve, onStep) => desk.decide(sheet, approve, onStep)} />
      ) : null}
    </View>
  );
}

/** The tabs the role in the open household can use (§10.7; ADR 0033). */
export function tabsFor(desk: Desk): Tab[] {
  return TABS.map((x) => x.key).filter((k) => (
    k === "chat" ? desk.can("household.all_records")
      : k === "docs" ? desk.can("documents.read_all") || desk.can("documents.read_own")
        : k === "money" ? desk.can("finance.read")
          : true));
}

export function Shell({ tab, setTab, pendingCount, tabs, children }: {
  tab: Tab; setTab: (t: Tab) => void; pendingCount: number; tabs?: Tab[]; children: React.ReactNode;
}) {
  const t = useTheme();
  const { wide } = useWide();
  const side = mirrored(useI18n().rtl);
  // One tree for both layouts: the screen sits in the same slot whether the
  // rail or the bottom bar is shown, so crossing 900 px (resizing a window,
  // rotating a tablet) never remounts it or loses what the user typed.
  const nav = TABS.filter((x) => !tabs || tabs.includes(x.key)).map((x) => (
    <NavItem key={x.key} tab={x.key} icon={x.icon} rail={wide} on={tab === x.key} onPress={() => setTab(x.key)}
      badge={x.key === "home" ? pendingCount : undefined} />
  ));
  return (
    <View {...side} style={[side.style, { flex: 1, flexDirection: wide ? "row" : "column", backgroundColor: t.bg }]}>
      {wide ? (
        <View testID="nav" accessibilityRole="tablist" style={{ width: 96, alignItems: "center", paddingTop: 22, gap: 6, borderEndWidth: 1, borderEndColor: t.line, backgroundColor: t.panel }}>
          <View style={{ marginBottom: 14 }}><Logo size={52} /></View>
          {nav}
        </View>
      ) : null}
      <View key="screen" style={{ flex: 1 }}>
        <OfflineBanner />
        {children}
      </View>
      {wide ? null : (
        <View testID="nav" accessibilityRole="tablist" style={[styles.row, { borderTopWidth: 1, borderTopColor: t.line, backgroundColor: t.panel, paddingHorizontal: 4, paddingTop: 10, paddingBottom: 14, gap: 0, justifyContent: "space-around" }]}>
          {nav}
        </View>
      )}
    </View>
  );
}
