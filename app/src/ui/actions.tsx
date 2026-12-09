import { parseTime, PendingAction } from "../lib";
import React from "react";
import { Text, View } from "react-native";

import { Body, Button, Card, styles } from "./basics";
import { useTheme } from "./theme";

function PackSummary({ args }: { args: Record<string, any> }) {
  const t = useTheme();
  return (
    <View style={{ gap: 4 }}>
      {(args.reminders ?? []).map((r: any, i: number) => (
        <Body key={i} size={14}>• Reminder: {r.title} · {String(r.due_at).slice(0, 10)}</Body>
      ))}
      {args.calendar_events ? <Body size={14}>• Calendar file with {args.calendar_events.length} event(s)</Body> : null}
      {args.draft_message ? (
        <View style={{ backgroundColor: t.panel2, borderRadius: 10, padding: 10, marginTop: 4 }}>
          <Text style={{ color: t.muted, fontSize: 12, fontWeight: "700" }}>Draft to {args.draft_message.to} (not sent)</Text>
          <Text style={{ color: t.text, fontSize: 14 }}>{args.draft_message.text}</Text>
        </View>
      ) : null}
    </View>
  );
}

/** An action SPIDY prepared and is holding until this device signs the approval. */
export function ApprovalCard({ action, onApprove, onDecline, busy, deviceNote }: {
  action: PendingAction; onApprove: () => void; onDecline: () => void; busy?: boolean; deviceNote?: string;
}) {
  const t = useTheme();
  const subject = action.args.employee ?? action.args.person ?? action.args.member;
  return (
    <Card style={{ borderColor: t.urgent }}>
      <Text style={{ color: t.text, fontSize: 17, fontWeight: "800" }}>{subject ? `Renewal pack · ${subject}` : action.tool_id}</Text>
      <Body muted>{action.spoken_summary}</Body>
      {action.args.reminders ? <PackSummary args={action.args} /> : <Text style={{ color: t.muted, fontFamily: "monospace", fontSize: 12 }}>{JSON.stringify(action.args)}</Text>}
      {action.payload_hash ? (
        <Text selectable style={{ color: t.muted, fontFamily: "monospace", fontSize: 11 }}>
          Fingerprint (SHA-256): {action.payload_hash}
        </Text>
      ) : null}
      <Body muted size={12}>
        Expires {parseTime(action.expires_at).toLocaleTimeString()}. Approving signs this exact content with this device's key.{deviceNote ? ` ${deviceNote}` : ""}
      </Body>
      <View style={styles.row}>
        <Button label="Approve with this device" onPress={onApprove} busy={busy} />
        <Button label="Decline" kind="danger" onPress={onDecline} disabled={busy} />
      </View>
    </Card>
  );
}

export function ResultCard({ action, onCalendar, onCopy, onWhatsApp }: {
  action: PendingAction; onCalendar?: () => void; onCopy?: (text: string) => void; onWhatsApp?: (text: string) => void;
}) {
  const t = useTheme();
  const r = action.result ?? {};
  const draft = r.draft_message;
  return (
    <Card style={{ borderColor: t.ok }}>
      <Text style={{ color: t.text, fontSize: 16, fontWeight: "800" }}>Done · {action.args.employee ?? action.tool_id}</Text>
      <Body size={14}>• {(r.reminder_ids ?? []).length} reminder(s) created</Body>
      <Body size={14}>• Calendar file ready</Body>
      {draft ? <Body size={14}>• Draft message ready (you send it)</Body> : null}
      {draft ? <Text style={{ color: t.text, backgroundColor: t.panel2, padding: 10, borderRadius: 10 }}>{draft.text}</Text> : null}
      <View style={styles.wrap}>
        {onCalendar ? <Button small kind="ghost" label="Calendar (.ics)" onPress={onCalendar} /> : null}
        {draft && onWhatsApp ? <Button small kind="ghost" label="Open in WhatsApp" onPress={() => onWhatsApp(draft.text)} /> : null}
        {draft && onCopy ? <Button small kind="ghost" label="Copy draft" onPress={() => onCopy(draft.text)} /> : null}
      </View>
    </Card>
  );
}
