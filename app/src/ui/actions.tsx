import { parseTime, PendingAction, uaeClock } from "../lib";
import { useOnline } from "../lib/network";
import { useI18n } from "../i18n";
import React, { useCallback, useRef, useState } from "react";
import { Pressable, View } from "react-native";

import { Button, styles, Tag } from "./basics";
import { Icon, IconName } from "./icon";
import { T } from "./text";
import { useTheme } from "./theme";

/** Who a pack is for. Current payloads use `member`; older ones used other keys. */
export function actionSubject(action: PendingAction): string | undefined {
  return action.args.member ?? action.args.person ?? action.args.employee;
}

/** Who an action affects, in words, or null when the payload does not say. */
export function whoOf(action: PendingAction, tr: (k: string, v?: Record<string, string | number>) => string): string | null {
  const a = action.args ?? {};
  // Forget-all erases only your own memories (owner-only rows, ADR 0060).
  if (["data_export", "account_delete", "voice_profile_delete", "memory_forget_all", "reminder_delete"].includes(action.tool_id)) {
    return tr("sheet.whoYou");
  }
  if (action.tool_id === "household_invite") return tr("sheet.whoInvited");
  // A draft affects only you: SPIDY never contacts its recipient (ADR 0065).
  if (action.tool_id === "email_draft") return null;
  if (typeof a.who === "string" && a.who) return a.who;
  if (Array.isArray(a.members) && a.members.length) return a.members.join(", ");
  return actionSubject(action) ?? (typeof a.member === "string" ? a.member : null);
}

/** Tools with a written "if you approve" line (approval.after.*). */
const AFTER = new Set(["task_create", "shopping_add", "calendar_add", "prepare_renewal_pack", "document_delete", "reminder_delete",
  "memory_forget_all", "voice_profile_delete", "data_export", "household_invite", "member_remove", "household_access",
  "account_delete"]);

/** Who it affects, what the level means, and what approving does, in one place (audit U1). */
function Facts({ action, expires }: { action: PendingAction; expires?: string }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const who = whoOf(action, tr);
  const level = Math.min(4, Math.max(2, action.level));
  const rows: { icon: IconName; text: string; strong?: boolean }[] = [];
  if (who) rows.push({ icon: "group", text: tr("sheet.who", { who }) });
  if (AFTER.has(action.tool_id)) {
    const eraseOn = action.args.erase_on ? date(String(action.args.erase_on).slice(0, 10), false) : "";
    // Only a pack with a message in it says what happens to that message.
    const after = action.tool_id === "prepare_renewal_pack" && action.args.draft_message ? "prepare_renewal_pack_draft" : action.tool_id;
    rows.push({ icon: "arrow-forward", text: tr(`approval.after.${after}`, { date: eraseOn }), strong: true });
  }
  const levelKey = action.tool_id === "email_draft" ? "draft" : String(level);
  rows.push({ icon: level >= 4 ? "fingerprint" : level === 3 ? "vpn-key" : "touch-app", text: tr(`approval.level.${levelKey}`) });
  if (expires) rows.push({ icon: "timer", text: tr("approval.expires", { time: expires }) });
  return (
    <View style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, gap: 8 }}>
      <T w={700} size={12} muted>{tr("approval.factsTitle")}</T>
      {rows.map((r, i) => (
        <View key={i} style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name={r.icon} size={17} color={t.muted} />
          <T size={14} w={r.strong ? 700 : undefined} style={{ flex: 1 }}>{r.text}</T>
        </View>
      ))}
    </View>
  );
}

/** One decision per card: a second tap (approve or decline) is ignored until the first has finished. */
function useOneDecision(onApprove: () => unknown, onDecline: () => unknown) {
  const held = useRef(false);
  const once = useCallback((fn: () => unknown) => () => {
    if (held.current) return;
    held.current = true;
    Promise.resolve().then(fn).catch(() => {}).finally(() => { held.current = false; });
  }, []);
  return { approve: once(onApprove), decline: once(onDecline) };
}

function expiryTime(action: PendingAction): string {
  return uaeClock(parseTime(action.expires_at)).slice(11);
}

function PackSummary({ args }: { args: Record<string, any> }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  return (
    <View style={{ gap: 8 }}>
      {(args.reminders ?? []).map((r: any, i: number) => (
        <View key={i} style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="alarm" size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.reminder", { title: r.title, date: date(String(r.due_at)) })}</T>
        </View>
      ))}
      {args.calendar_events ? (
        <View style={styles.row}>
          <Icon name="event" size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.calendar", { n: args.calendar_events.length })}</T>
        </View>
      ) : null}
      {args.email_to?.masked ? (
        <View style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="mail-outline" size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.emailTo", { to: args.email_to.masked })}</T>
        </View>
      ) : null}
      {args.calendar_to?.account ? (
        <View style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="event-available" size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.googleTo", { account: args.calendar_to.account })}</T>
        </View>
      ) : null}
      {args.draft_message ? (
        <View style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, marginTop: 2, gap: 4 }}>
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
    <View style={[styles.row, { flexBasis: "47%", flexGrow: 1, ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, paddingVertical: 8, paddingHorizontal: 8 }]}>
      <Icon name={icon} size={18} color={t.muted} />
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
  } else if (action.tool_id === "household_invite") {
    lines.push({ icon: "person-add", text: tr("approval.inviteAs", { role: tr(`access.role.${a.role}`) }) });
  } else if (action.tool_id === "member_remove") {
    lines.push({ icon: "person-remove", text: tn("approval.removeWhat", a.documents ?? 0, { name: a.member }) });
  } else if (action.tool_id === "email_draft") {
    return <DraftLines args={a} />;
  } else if (action.tool_id === "household_access") {
    lines.push({ icon: "manage-accounts", text: tr("approval.accessChange", {
      who: a.who, from: tr(`access.role.${a.from}`), to: tr(`access.role.${a.role}`) }) });
  } else {
    // Anything else is told in the summary above; never raw JSON.
    return null;
  }
  return (
    <View style={{ gap: 8 }}>
      {lines.map((l, i) => (
        <View key={i} style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name={l.icon} size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{l.text}</T>
        </View>
      ))}
    </View>
  );
}

/** An email draft (ADR 0065): who it is for, the text, and where it goes if approved. */
function DraftLines({ args }: { args: Record<string, any> }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View style={{ gap: 8 }}>
      <View style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, gap: 4 }}>
        <T w={700} size={12} muted>{tr("approval.draftFor", { to: args.to_address ? `${args.to} · ${args.to_address}` : args.to })}</T>
        <T w={700} size={14}>{tr("approval.draftSubject", { subject: args.subject })}</T>
        <T size={14} selectable>{args.body}</T>
      </View>
      {args.email_to?.masked ? (
        <View style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="mail-outline" size={17} color={t.muted} />
          <T size={14} style={{ flex: 1 }}>{tr("approval.draftEmailTo", { to: args.email_to.masked })}</T>
        </View>
      ) : null}
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <Icon name="block" size={17} color={t.muted} />
        <T size={14} style={{ flex: 1 }}>{tr("approval.draftNotSent")}</T>
      </View>
    </View>
  );
}

/** The mail app link: the person sends it from their own account. */
export function mailtoOf(draft: { to_address?: string; subject?: string; body?: string }): string {
  const q = `subject=${encodeURIComponent(draft.subject ?? "")}&body=${encodeURIComponent(draft.body ?? "")}`;
  return `mailto:${draft.to_address ? encodeURIComponent(draft.to_address) : ""}?${q}`;
}

/** L2: a reversible change that touches other family members. One tap in this signed-in app. */
function OneTapCard({ action, onApprove, onDecline, busy }: {
  action: PendingAction; onApprove: () => unknown; onDecline: () => unknown; busy?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const online = useOnline();
  const press = useOneDecision(onApprove, onDecline);
  return (
    <View style={{ ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong, padding: 16, gap: 8 }}>
      <View style={[styles.row, { justifyContent: "space-between", flexWrap: "wrap" }]}>
        <Tag label={tr("approval.oneTapTag")} color={t.text} tint={t.raised} icon="touch-app" />
        <T size={12} muted>{tr(action.tool_id === "email_draft" ? "approval.oneTapWhyDraft" : "approval.oneTapWhy")}</T>
      </View>
      <T w={800} size={17}>{tr(`approval.tool.${action.tool_id}`)}</T>
      <T size={14} muted>{action.spoken_summary}</T>
      <PayloadLines action={action} />
      <Facts action={action} expires={expiryTime(action)} />
      <View style={[styles.row, { flexWrap: "wrap" }]}>
        <View style={{ flexGrow: 1 }}>
          <Button label={tr("approval.confirm")} icon="check" onPress={press.approve} busy={busy} disabled={!online} block />
        </View>
        <Button label={tr("approval.notNow")} kind="ghost" onPress={press.decline} disabled={busy || !online} />
      </View>
      {!online ? <T size={13} muted>{tr("approval.needsConnection")}</T> : null}
    </View>
  );
}

/** The content's fingerprint and the key note, folded away: for whoever wants to check them. */
function TechnicalDetails({ hash, note }: { hash?: string; note?: string }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [open, setOpen] = useState(false);
  if (!hash && !note) return null;
  return (
    <View style={{ gap: 8 }}>
      <Pressable onPress={() => setOpen(!open)} accessibilityRole="button" accessibilityLabel={tr("approval.technical")}
        aria-expanded={open} style={[styles.row, { gap: 4, minHeight: 32, alignSelf: "flex-start" }]}>
        <T w={700} size={13} muted>{tr("approval.technical")}</T>
        <Icon name={open ? "expand-less" : "expand-more"} size={18} color={t.muted} />
      </Pressable>
      {open ? (
        <View style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, paddingVertical: 8, paddingHorizontal: 12, gap: 4 }}>
          {hash ? <T size={11} muted>{tr("approval.fingerprint")}</T> : null}
          {hash ? <T mono selectable size={12} style={{ writingDirection: "ltr", textAlign: "left" }}>{hash}</T> : null}
          {note ? <T size={12} muted>{note}</T> : null}
        </View>
      ) : null}
    </View>
  );
}

/** An action SPIDY prepared and is holding until this device signs the approval. */
export function ApprovalCard({ action, onApprove, onDecline, busy, deviceNote, error, bare }: {
  action: PendingAction; onApprove: () => unknown; onDecline: () => unknown; busy?: boolean; deviceNote?: string; error?: string;
  /** Inside the ApprovalSheet: no border of its own. */
  bare?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const online = useOnline();
  const press = useOneDecision(onApprove, onDecline);
  if (action.level <= 2) return <OneTapCard action={action} onApprove={onApprove} onDecline={onDecline} busy={busy} />;
  const subject = action.tool_id === "prepare_renewal_pack" ? actionSubject(action) : undefined;
  // L4 (§10.5): approving also needs a passkey check bound to this action (ADR 0016, 0017).
  const stepUp = action.level >= 4;
  const expires = expiryTime(action);
  return (
    <View style={bare ? { gap: 12 } : { ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong, padding: 16, gap: 12 }}>
      <View style={[styles.row, { justifyContent: "space-between", flexWrap: "wrap" }]}>
        <Tag label={tr("approval.tag")} color={t.text} tint={t.raised} icon="verified-user" />
        <View style={[styles.row, { gap: 4 }]}>
          <Icon name="timer" size={16} />
          <T size={13} muted>{tr("approval.expires", { time: expires })}</T>
        </View>
      </View>
      <T w={800} size={19}>{subject ? tr("approval.packFor", { name: subject }) : tr(`approval.tool.${action.tool_id}`)}</T>
      <T size={14} muted>{action.spoken_summary}</T>
      {action.args.reminders ? <PackSummary args={action.args} /> : <PayloadLines action={action} />}
      <Facts action={action} />
      <View style={[styles.wrap]}>
        <Guarantee icon="tag" label={tr("approval.bound")} />
        <Guarantee icon="timer" label={tr("approval.expires", { time: expires })} />
        <Guarantee icon="looks-one" label={tr("approval.once")} />
        <Guarantee icon="vpn-key" label={tr("approval.deviceKey")} />
        {stepUp ? <Guarantee icon="fingerprint" label={tr("approval.passkeyCheck")} /> : null}
      </View>
      <TechnicalDetails hash={action.payload_hash ?? undefined} note={deviceNote} />
      <View style={[styles.row, { flexWrap: "wrap" }]}>
        <View style={{ flexGrow: 1 }}>
          <Button label={stepUp ? tr("approval.approvePasskey") : tr("approval.approve")} icon="fingerprint" onPress={press.approve} busy={busy}
            disabled={!online} block />
        </View>
        <Button label={tr("approval.decline")} kind="ghost" onPress={press.decline} disabled={busy || !online} />
      </View>
      {!online ? <T size={13} muted>{tr("approval.needsConnection")}</T> : null}
      {error ? <T size={13} color={t.expired} accessibilityLiveRegion="polite">{error}</T> : null}
    </View>
  );
}

export function ResultCard({ action, onCalendar, onCopy, onWhatsApp, onMail }: {
  action: PendingAction; onCalendar?: () => void; onCopy?: (text: string) => void; onWhatsApp?: (text: string) => void;
  onMail?: (url: string) => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const r = action.result ?? {};
  if (action.tool_id === "email_draft" && r.draft) {
    const d = r.draft;
    const masked = action.args.email_to?.masked;
    return (
      <View style={{ ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.ok, padding: 16, gap: 8 }}>
        <View style={styles.row}>
          <Icon name="mail-outline" size={20} color={t.ok} />
          <T w={800} size={16} style={{ flex: 1 }}>{tr("result.emailDraft", { to: d.to })}</T>
        </View>
        <View style={{ ...t.inner, backgroundColor: t.panel2, padding: 8, borderRadius: t.radiusInner, gap: 4 }}>
          <T w={700} size={14}>{d.subject}</T>
          <T size={14} selectable>{d.body}</T>
        </View>
        {masked ? (
          <View style={styles.row}>
            <Icon name="check" size={17} color={t.ok} />
            <T size={14} style={{ flex: 1 }}>{tr("result.emailedYou", { to: masked })}</T>
          </View>
        ) : null}
        <View style={styles.wrap}>
          {onMail ? <Button small kind="ghost" icon="mail-outline" label={tr("result.mailApp")} onPress={() => onMail(mailtoOf(d))} /> : null}
          {onCopy ? <Button small kind="ghost" icon="content-copy" label={tr("result.copyEmail")}
            onPress={() => onCopy(`${d.subject}\n\n${d.body}`)} /> : null}
        </View>
      </View>
    );
  }
  const draft = r.draft_message;
  const line = (icon: IconName, text: string) => (
    <View style={styles.row}>
      <Icon name={icon} size={17} color={t.ok} />
      <T size={14} style={{ flex: 1 }}>{text}</T>
    </View>
  );
  return (
    <View style={{ ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.ok, padding: 16, gap: 8 }}>
      <View style={styles.row}>
        <Icon name="check-circle" size={20} color={t.ok} />
        <T w={800} size={16} style={{ flex: 1 }}>{tr("result.title", { name: actionSubject(action) ?? action.tool_id })}</T>
      </View>
      {line("alarm", tr("result.reminders", { n: (r.reminder_ids ?? []).length }))}
      {line("event", tr("result.calendar"))}
      {draft ? line("edit-note", tr("result.draft")) : null}
      {draft ? <T size={14} style={{ ...t.inner, backgroundColor: t.panel2, padding: 8, borderRadius: t.radiusInner }}>{draft.text}</T> : null}
      <View style={styles.wrap}>
        {onCalendar ? <Button small kind="ghost" icon="event" label={tr("result.ics")} onPress={onCalendar} /> : null}
        {draft && onWhatsApp ? <Button small kind="ghost" icon="chat" label={tr("result.whatsapp")} onPress={() => onWhatsApp(draft.text)} /> : null}
        {draft && onCopy ? <Button small kind="ghost" icon="content-copy" label={tr("result.copy")} onPress={() => onCopy(draft.text)} /> : null}
      </View>
    </View>
  );
}
