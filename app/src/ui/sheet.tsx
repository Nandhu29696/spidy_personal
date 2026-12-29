// The ApprovalSheet (blueprint §19.3, §19.19; FIGMA_SPEC C10; ADR 0035): an
// L3 or L4 approval opened from Notifications. Full screen on phones, a
// centred 560 dialog on wide screens. It holds the ApprovalCard (who it
// affects, what approving does, the level) plus a live countdown. Steps:
// Review, StepUp (L4: the passkey prompt is up), Done, Failed, Expired.
// Focus moves to the title when it opens; Escape closes it on the web.
import React, { useEffect, useRef, useState } from "react";
import { Modal, Platform, ScrollView, View } from "react-native";

import { useI18n } from "../i18n";
import { parseTime, type Outcome, type PendingAction } from "../lib";
import { ApprovalCard } from "./actions";
import { Button, IconButton, styles } from "./basics";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { useTheme } from "./theme";

type Phase = "review" | "busy" | "stepUp" | "done" | "declined" | "failed";

function useSecondsLeft(expiresAt: string): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return Math.max(0, Math.floor((parseTime(expiresAt).getTime() - now) / 1000));
}

function clock(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function Banner({ icon, color, tint, title, body }: { icon: IconName; color: string; tint: string; title: string; body?: string }) {
  const t = useTheme();
  return (
    <View accessibilityLiveRegion="polite" style={{ backgroundColor: tint, borderColor: color, borderWidth: 1, borderRadius: t.radiusInner, padding: 16, gap: 8 }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name={icon} size={22} color={color} />
        <T w={800} size={16} style={{ flex: 1 }}>{title}</T>
      </View>
      {body ? <T size={14} muted>{body}</T> : null}
    </View>
  );
}

export function ApprovalSheet({ action, wide, decide, error, deviceNote, onClose }: {
  action: PendingAction;
  wide: boolean;
  /** Runs the approval; `onStep` says when the passkey prompt is up. */
  decide: (approve: boolean, onStep: (step: "stepUp" | "signing") => void) => Promise<Outcome>;
  error?: string;
  deviceNote?: string;
  onClose: () => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [phase, setPhase] = useState<Phase>("review");
  const left = useSecondsLeft(action.expires_at);
  const expired = left <= 0 && (phase === "review" || phase === "failed");
  const title = useRef<View>(null);

  useEffect(() => {
    // Focus moves to the title when the sheet opens (C10).
    const timer = setTimeout(() => (title.current as any)?.focus?.(), 50);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (Platform.OS !== "web" || typeof document === "undefined") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && phase !== "busy" && phase !== "stepUp") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, phase]);

  const run = async (approve: boolean) => {
    setPhase("busy");
    const outcome = await decide(approve, (step) => setPhase(step === "stepUp" ? "stepUp" : "busy"));
    setPhase(outcome === "approved" ? "done" : outcome === "declined" ? "declined" : outcome === "cancelled" ? "review" : "failed");
  };

  const working = phase === "busy" || phase === "stepUp";
  const finished = phase === "done" || phase === "declined";
  const heading = phase === "done" ? "sheet.titleDone" : phase === "declined" ? "sheet.titleDeclined"
    : expired ? "sheet.titleExpired" : phase === "failed" ? "sheet.titleFailed" : "sheet.title";
  let status: React.ReactNode = null;
  if (phase === "stepUp") {
    status = <Banner icon="fingerprint" color={t.lineStrong} tint={t.panel2} title={tr("sheet.stepUp")} body={tr("sheet.stepUpBody")} />;
  } else if (phase === "done") {
    status = <Banner icon="check-circle" color={t.ok} tint={t.okTint}
      title={action.tool_id === "prepare_renewal_pack" ? tr("sheet.donePack") : tr("sheet.done")} />;
  } else if (phase === "declined") {
    status = <Banner icon="block" color={t.muted} tint={t.panel2} title={tr("sheet.declined")} />;
  } else if (expired) {
    status = <Banner icon="timer-off" color={t.expired} tint={t.expiredTint} title={tr("sheet.expired")} />;
  } else if (phase === "failed") {
    status = <Banner icon="error-outline" color={t.expired} tint={t.expiredTint} title={tr("sheet.failed")} body={error} />;
  }

  const content = (
    <View style={{ gap: 16 }}>
      <View style={[styles.row, { gap: 8 }]}>
        <View ref={title} accessibilityRole="header" {...({ tabIndex: -1 } as any)} style={{ flex: 1, ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as any) : null) }}>
          <T w={800} size={wide ? 22 : 24}>{tr(heading)}</T>
        </View>
        <IconButton icon="close" label={tr("sheet.close")} onPress={working ? () => {} : onClose} />
      </View>
      {!finished && !expired ? (
        <View style={[styles.row, { gap: 8 }]} accessibilityLabel={tr("sheet.timeLeft", { time: clock(left) })}>
          <Icon name="timer" size={18} color={left < 60 ? t.expired : t.muted} />
          <T size={14} color={left < 60 ? t.expired : undefined} muted={left >= 60} style={{ fontVariant: ["tabular-nums"] }}>
            {tr("sheet.timeLeft", { time: clock(left) })}
          </T>
        </View>
      ) : null}
      {status}
      {finished || expired ? (
        <Button label={tr("sheet.close")} kind="ghost" onPress={onClose} />
      ) : phase === "failed" ? (
        <View style={styles.wrap}>
          <Button label={tr("sheet.tryAgain")} icon="refresh" onPress={() => setPhase("review")} />
          <Button label={tr("sheet.close")} kind="ghost" onPress={onClose} />
        </View>
      ) : (
        <ApprovalCard bare action={action} busy={working} deviceNote={deviceNote} error={phase === "review" ? error : undefined}
          onApprove={() => run(true)} onDecline={() => run(false)} />
      )}
    </View>
  );

  return (
    <Modal visible transparent animationType="fade" onRequestClose={working ? () => {} : onClose}>
      {wide ? (
        <View style={{ flex: 1, backgroundColor: t.scrim, alignItems: "center", justifyContent: "center", padding: 24 }}>
          <View accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true } as any)}
            style={{ width: 560, maxWidth: "100%", maxHeight: "92%", ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong }}>
            <ScrollView contentContainerStyle={{ padding: 24 }}>{content}</ScrollView>
          </View>
        </View>
      ) : (
        <View accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true } as any)} style={{ flex: 1, backgroundColor: t.bg }}>
          <ScrollView contentContainerStyle={{ padding: 16, paddingTop: 24, paddingBottom: 64 }}>{content}</ScrollView>
        </View>
      )}
    </Modal>
  );
}
