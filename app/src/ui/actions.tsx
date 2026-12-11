import { parseTime, PendingAction } from "../lib";
import { useOnline } from "../lib/network";
import { useI18n } from "../i18n";
import React from "react";
import { View } from "react-native";

import { Button, styles, Tag } from "./basics";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { useTheme } from "./theme";
import { VisualHash } from "./visual";

/** Who a pack is for. Current payloads use `member`; older ones used other keys. */
export function actionSubject(action: PendingAction): string | undefined {
  return action.args.member ?? action.args.person ?? action.args.employee;
}

function PackSummary({ args }: { args: Record<string, any> }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  return (
    <View style={{ gap: 6 }}>
      {(args.reminders ?? []).map((r: any, i: number) => (
        <View key={i} style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="alarm" size={17} color={t.accent} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.reminder", { title: r.title, date: date(String(r.due_at)) })}</T>
        </View>
      ))}
      {args.calendar_events ? (
        <View style={styles.row}>
          <Icon name="event" size={17} color={t.accent} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.calendar", { n: args.calendar_events.length })}</T>
        </View>
      ) : null}
      {args.draft_message ? (
        <View style={{ backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, marginTop: 2, gap: 4 }}>
          <T w={700} size={12} muted>{tr("approval.draftTo", { name: args.draft_message.to })}</T>
          <T size={14}>{args.draft_message.text}</T>
        </View>
      ) : null}
    </View>
  );
}

function Guarantee({ icon, label }: { icon: IconName; label: string }) {
  const t = useTheme();
  return (
    <View style={[styles.row, { flexBasis: "47%", flexGrow: 1, backgroundColor: t.panel2, borderRadius: 12, paddingVertical: 8, paddingHorizontal: 10 }]}>
      <Icon name={icon} size={18} color={t.accent} />
      <T size={13} style={{ flex: 1 }}>{label}</T>
    </View>
  );
}

/** Plain-language lines for the payload of a Phase 2 action (never raw JSON for known tools). */
function PayloadLines({ action }: { action: PendingAction }) {
  const t = useTheme();
  const { t: tr, tn, date, docLabel } = useI18n();
  const a = action.args;
  const lines: { icon: IconName; text: string }[] = [];
  if (action.tool_id === "task_create") {
    lines.push({ icon: "task-alt", text: `${tr(`kind.${a.kind}`)} · ${a.title}` });
    if (a.member) lines.push({ icon: "person", text: tr("approval.forMember", { name: a.member }) });
    if (a.due_at) lines.push({ icon: "event", text: date(String(a.due_at).slice(0, 10), true) });
  } else if (action.tool_id === "shopping_add") {
    for (const item of a.items ?? []) lines.push({ icon: "shopping-cart", text: item.quantity ? `${item.title} · ${item.quantity}` : item.title });
  } else if (action.tool_id === "calendar_add") {
    lines.push({ icon: "event", text: `${a.title} · ${date(String(a.starts_at).slice(0, 10), true)} ${String(a.starts_at).slice(11, 16)}` });
    if (a.members?.length) lines.push({ icon: "group", text: a.members.join(", ") });
  } else if (action.tool_id === "document_delete") {
    lines.push({ icon: "delete-outline", text: `${a.member} · ${docLabel(a.doc_type)} · ${date(a.expiry_date)}` });
  } else if (action.tool_id === "memory_forget_all") {
    lines.push({ icon: "psychology", text: tr("approval.forgetCount", { n: a.count ?? 0 }) });
  } else if (action.tool_id === "voice_profile_delete") {
    lines.push({ icon: "record-voice-over", text: tn("approval.voiceTakes", a.recordings ?? 0, { name: a.name }) });
  } else if (action.tool_id === "data_export") {
    lines.push({ icon: "download", text: tr("approval.exportWhat") });
  } else {
    return <T mono size={12} muted>{JSON.stringify(a)}</T>;
  }
  return (
    <View style={{ gap: 6 }}>
      {lines.map((l, i) => (
        <View key={i} style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name={l.icon} size={17} color={t.accent} />
          <T size={14} style={{ flex: 1 }}>{l.text}</T>
        </View>
      ))}
    </View>
  );
}

/** L2: a reversible change that touches other family members. One tap in this signed-in app. */
function OneTapCard({ action, onApprove, onDecline, busy }: {
  action: PendingAction; onApprove: () => void; onDecline: () => void; busy?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const online = useOnline();
  return (
    <View style={{ backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.violet, padding: 16, gap: 10 }}>
      <View style={[styles.row, { justifyContent: "space-between", flexWrap: "wrap" }]}>
        <Tag label={tr("approval.oneTapTag")} color={t.violet} tint={t.violetTint} icon="touch-app" />
        <T size={12} muted>{tr("approval.oneTapWhy")}</T>
      </View>
      <T w={800} size={17}>{tr(`approval.tool.${action.tool_id}`)}</T>
      <T size={14} muted>{action.spoken_summary}</T>
      <PayloadLines action={action} />
      <View style={[styles.row, { flexWrap: "wrap" }]}>
        <View style={{ flexGrow: 1 }}>
          <Button label={tr("approval.confirm")} icon="check" onPress={onApprove} busy={busy} disabled={!online} block />
        </View>
        <Button label={tr("approval.notNow")} kind="ghost" onPress={onDecline} disabled={busy || !online} />
      </View>
      {!online ? <T size={13} muted>{tr("approval.needsConnection")}</T> : null}
    </View>
  );
}

/** An action SPIDY prepared and is holding until this device signs the approval. */
export function ApprovalCard({ action, onApprove, onDecline, busy, deviceNote, error, bare }: {
  action: PendingAction; onApprove: () => void; onDecline: () => void; busy?: boolean; deviceNote?: string; error?: string;
  /** Inside the ApprovalSheet: no border of its own. */
  bare?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const online = useOnline();
  if (action.level <= 2) return <OneTapCard action={action} onApprove={onApprove} onDecline={onDecline} busy={busy} />;
  const subject = action.tool_id === "prepare_renewal_pack" ? actionSubject(action) : undefined;
  // L4 (§10.5): approving also needs a passkey check bound to this action (ADR 0016, 0017).
  const stepUp = action.level >= 4;
  const expires = parseTime(action.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  return (
    <View style={bare ? { gap: 12 } : { backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.accent, padding: 18, gap: 12 }}>
      <View style={[styles.row, { justifyContent: "space-between", flexWrap: "wrap" }]}>
        <Tag label={tr("approval.tag", { level: action.level })} color={t.accent} tint={t.accentTint} icon="verified-user" />
        <View style={[styles.row, { gap: 4 }]}>
          <Icon name="timer" size={16} />
          <T size={13} muted>{tr("approval.expires", { time: expires })}</T>
        </View>
      </View>
      <T w={800} size={19}>{subject ? tr("approval.packFor", { name: subject }) : tr(`approval.tool.${action.tool_id}`)}</T>
      <T size={14} muted>{action.spoken_summary}</T>
      {action.args.reminders ? <PackSummary args={action.args} /> : <PayloadLines action={action} />}
      {action.payload_hash ? (
        <View style={{ gap: 8 }}>
          <VisualHash hash={action.payload_hash} />
          <View style={{ backgroundColor: t.panel2, borderRadius: 12, paddingVertical: 10, paddingHorizontal: 12 }}>
            <T size={11} muted>{tr("approval.fingerprint")}</T>
            <T mono selectable size={12} style={{ writingDirection: "ltr", textAlign: "left" }}>{action.payload_hash}</T>
          </View>
        </View>
      ) : null}
      <View style={[styles.wrap]}>
        <Guarantee icon="tag" label={tr("approval.bound")} />
        <Guarantee icon="timer" label={tr("approval.expires", { time: expires })} />
        <Guarantee icon="looks-one" label={tr("approval.once")} />
        <Guarantee icon="vpn-key" label={tr("approval.deviceKey")} />
        {stepUp ? <Guarantee icon="fingerprint" label={tr("approval.passkeyCheck")} /> : null}
      </View>
      {deviceNote ? <T size={12} muted>{deviceNote}</T> : null}
      <View style={[styles.row, { flexWrap: "wrap" }]}>
        <View style={{ flexGrow: 1 }}>
          <Button label={stepUp ? tr("approval.approvePasskey") : tr("approval.approve")} icon="fingerprint" onPress={onApprove} busy={busy}
            disabled={!online} block />
        </View>
        <Button label={tr("approval.decline")} kind="ghost" onPress={onDecline} disabled={busy || !online} />
      </View>
      {!online ? <T size={13} muted>{tr("approval.needsConnection")}</T> : null}
      {error ? <T size={13} color={t.expired} accessibilityLiveRegion="polite">{error}</T> : null}
    </View>
  );
}

export function ResultCard({ action, onCalendar, onCopy, onWhatsApp }: {
  action: PendingAction; onCalendar?: () => void; onCopy?: (text: string) => void; onWhatsApp?: (text: string) => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const r = action.result ?? {};
  const draft = r.draft_message;
  const line = (icon: IconName, text: string) => (
    <View style={styles.row}>
      <Icon name={icon} size={17} color={t.ok} />
      <T size={14} style={{ flex: 1 }}>{text}</T>
    </View>
  );
  return (
    <View style={{ backgroundColor: t.panel, borderRadius: t.radiusInner, borderWidth: 1, borderColor: t.ok, padding: 16, gap: 8 }}>
      <View style={styles.row}>
        <Icon name="check-circle" size={20} color={t.ok} />
        <T w={800} size={16} style={{ flex: 1 }}>{tr("result.title", { name: actionSubject(action) ?? action.tool_id })}</T>
      </View>
      {line("alarm", tr("result.reminders", { n: (r.reminder_ids ?? []).length }))}
      {line("event", tr("result.calendar"))}
      {draft ? line("edit-note", tr("result.draft")) : null}
      {draft ? <T size={14} style={{ backgroundColor: t.panel2, padding: 10, borderRadius: 12 }}>{draft.text}</T> : null}
      <View style={styles.wrap}>
        {onCalendar ? <Button small kind="ghost" icon="event" label={tr("result.ics")} onPress={onCalendar} /> : null}
        {draft && onWhatsApp ? <Button small kind="ghost" icon="chat" label={tr("result.whatsapp")} onPress={() => onWhatsApp(draft.text)} /> : null}
        {draft && onCopy ? <Button small kind="ghost" icon="content-copy" label={tr("result.copy")} onPress={() => onCopy(draft.text)} /> : null}
      </View>
    </View>
  );
}
