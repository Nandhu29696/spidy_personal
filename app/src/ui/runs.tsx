// "What SPIDY did": recent requests, each with how it ended (audit U2).
// Built from the stored activity feed by groupRuns (lib/runs.ts); tapping a
// request opens its steps, approval steps included, in the timeline.
import React, { useMemo } from "react";
import { Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import { groupRuns, parseTime, type PendingAction, type RunStatus, type RunSummary, type TraceStep } from "../lib";
import { styles } from "./basics";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { Theme, useTheme } from "./theme";

function look(t: Theme, status: RunStatus): { icon: IconName; color: string; tint: string } {
  switch (status) {
    case "running": return { icon: "sync", color: t.accent, tint: t.accentTint };
    case "waiting": return { icon: "touch-app", color: t.violet, tint: t.violetTint };
    case "verified": return { icon: "verified", color: t.ok, tint: t.okTint };
    case "completed": return { icon: "check-circle", color: t.ok, tint: t.okTint };
    case "unverified": return { icon: "report-problem", color: t.due, tint: t.dueTint };
    case "failed": return { icon: "error-outline", color: t.expired, tint: t.expiredTint };
    case "blocked": return { icon: "gpp-bad", color: t.expired, tint: t.expiredTint };
    case "stopped": return { icon: "hourglass-disabled", color: t.due, tint: t.dueTint };
    default: return { icon: status === "declined" ? "block" : status === "expired" ? "timer-off" : "stop-circle", color: t.muted, tint: t.panel2 };
  }
}

function RunRow({ run, first, onOpen }: { run: RunSummary; first: boolean; onOpen: () => void }) {
  const t = useTheme();
  const { t: tr, tn, date, rtl } = useI18n();
  const l = look(t, run.status);
  const status = tr(`runs.status.${run.status}`);
  const when = run.startedAt ? parseTime(run.startedAt) : null;
  const time = when ? `${date(run.startedAt!.slice(0, 10), false)} ${when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}` : "";
  const facts = [time, tn("runs.steps", run.steps), run.approvals ? tn("runs.approvals", run.approvals) : ""].filter(Boolean).join(" · ");
  return (
    <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={tr("runs.open", { asked: run.asked, status })}
      style={{ flexDirection: "row", gap: 12, paddingVertical: 12, minHeight: 48, borderTopWidth: first ? 0 : 1, borderTopColor: t.line }}>
      <Icon name={run.live ? "graphic-eq" : "chat-bubble-outline"} size={19} color={t.muted} />
      <View style={{ flex: 1, gap: 6 }}>
        <T size={14} w={700} numberOfLines={2}>{run.asked}</T>
        <View style={[styles.row, { gap: 6, flexWrap: "wrap" }]}>
          <View style={[styles.row, { gap: 5, backgroundColor: l.tint, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 3 }]}>
            <Icon name={l.icon} size={14} color={l.color} />
            <T size={12} w={700} color={l.color}>{status}</T>
          </View>
          <T size={12} muted>{facts}</T>
        </View>
      </View>
      <View style={{ alignSelf: "center" }}><Icon name={rtl ? "chevron-left" : "chevron-right"} size={20} color={t.muted} /></View>
    </Pressable>
  );
}

export function RecentRuns({ events, pending, limit = 8, onOpen }: {
  events: TraceStep[]; pending: PendingAction[]; limit?: number; onOpen: (run: RunSummary) => void;
}) {
  const { t: tr } = useI18n();
  const runs = useMemo(() => groupRuns(events, new Set(pending.map((a) => a.id))).slice(0, limit), [events, pending, limit]);
  if (!runs.length) return <T size={13} muted>{tr("runs.none")}</T>;
  return (
    <View>
      {runs.map((r, k) => <RunRow key={r.runId} run={r} first={k === 0} onOpen={() => onOpen(r)} />)}
    </View>
  );
}
