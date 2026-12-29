/**
 * "SPIDY noticed" (ADR 0049): patterns SPIDY found in this person's own
 * records, offered as suggestions. Shown only with the `learning` consent.
 * The server sends structured facts; the words are composed here, in English
 * or Arabic. Accepting is the person's tap (L1 with undo; a task the whole
 * household sees asks for one more tap, L2). Nothing is paid or sent.
 */
import React, { useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import type { HouseholdTask, SpidyClient } from "../lib";
import { Button, Card, Icon, Skeleton, styles, T, Tag, useTheme } from "../ui";
import { ConfirmInline, ErrorLine, money, useLoad, useUndo } from "./kit";

export interface Insight {
  id: string;
  kind: "repeating_bill" | "late_payment" | "renewal_lead";
  status: string;
  params: Record<string, any>;
  proposal: { title: string; due: string; recurrence: string; visibility: string; amount: string | null };
}

interface Accepted { task: HouseholdTask; level: number }

export function Noticed({ client, hid, changes, onChanged }: {
  client: SpidyClient; hid: string; changes: number; onChanged: () => void;
}) {
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr } = i18n;
  const found = useLoad(() => client.get<{ enabled: boolean; items: Insight[] }>(`/households/${hid}/insights`), [client, hid, changes]);
  const after = () => { found.reload(); onChanged(); };
  const undo = useUndo(client, hid, after);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const turnOn = async () => {
    setBusy("consent");
    setError(null);
    try {
      await client.send("PUT", "/me/consents/learning", { granted: true });
      found.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(null);
    }
  };

  const decide = async (item: Insight, accept: boolean) => {
    setBusy(item.id);
    setError(null);
    try {
      if (accept) {
        const made = await client.send<Accepted>("POST", `/households/${hid}/insights/${item.id}/accept`);
        undo(tr("learn.added", { title: made.task.title }),
          made.level === 1 ? { collection: "tasks", id: made.task.id, action: "created" } : null);
        after();
      } else {
        await client.send("POST", `/households/${hid}/insights/${item.id}/dismiss`);
        found.reload();
      }
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(null);
    }
  };

  if (found.loading && !found.data) {
    return <Card title={tr("learn.title")} icon="auto-awesome"><Skeleton shape="rows" count={2} /></Card>;
  }
  if (!found.data) return null;

  if (!found.data.enabled) {
    return (
      <Card title={tr("learn.title")} icon="auto-awesome" right={<Tag label={tr("trust.aiAgent")} color={t.violet} />}>
        <T w={700} size={15}>{tr("learn.inviteTitle")}</T>
        <T size={14} muted style={{ lineHeight: 21 }}>{tr("learn.inviteBody")}</T>
        <View style={styles.wrap}>
          <Button small icon="auto-awesome" label={tr("learn.turnOn")} onPress={turnOn} busy={busy === "consent"} />
        </View>
        <T size={12} muted>{tr("learn.offLater")}</T>
        <ErrorLine text={error} />
      </Card>
    );
  }

  const items = found.data.items;
  return (
    <Card title={tr("learn.title")} icon="auto-awesome" right={<Tag label={tr("trust.aiAgent")} color={t.violet} />}>
      {!items.length ? <T size={14} muted>{tr("learn.none")}</T> : null}
      {items.map((item, k) => (
        <Suggestion key={item.id} item={item} first={k === 0} busy={busy === item.id}
          onAccept={() => decide(item, true)} onDismiss={() => decide(item, false)} />
      ))}
      <ErrorLine text={error} />
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <Icon name="rule" size={15} color={t.muted} />
        <T size={12} muted style={{ flex: 1 }}>{tr("learn.how")}</T>
      </View>
    </Card>
  );
}

function Suggestion({ item, first, busy, onAccept, onDismiss }: {
  item: Insight; first: boolean; busy: boolean; onAccept: () => void; onDismiss: () => void;
}) {
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr, date } = i18n;
  const [why, setWhy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const words = describe(item, i18n);
  const shared = item.proposal.visibility === "household";
  return (
    <View style={{ gap: 8, paddingVertical: 12, borderTopWidth: first ? 0 : 1, borderTopColor: t.line }} testID={`insight-${item.kind}`}>
      <T w={700} size={15} style={{ lineHeight: 22 }}>{words.headline}</T>
      <T size={14} muted style={{ lineHeight: 21 }}>{words.offer}</T>
      {why ? (
        <View style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 8, gap: 4 }}>
          {words.evidence.map((line) => <T key={line} size={13}>{line}</T>)}
          {item.params.strict ? <T size={12} color={t.muted}>{tr("learn.strict", { n: item.params.dismissed_before })}</T> : null}
        </View>
      ) : null}
      {confirming ? (
        <ConfirmInline busy={busy} text={tr("learn.confirmShared", { title: item.proposal.title, date: date(item.proposal.due, false) })}
          onConfirm={() => { setConfirming(false); onAccept(); }} onCancel={() => setConfirming(false)} />
      ) : (
        <View style={styles.wrap}>
          <Button small kind={first ? "primary" : "ghost"} icon="check" label={words.accept} busy={busy} onPress={shared ? () => setConfirming(true) : onAccept} />
          <Button small kind="ghost" label={tr("learn.notNow")} disabled={busy} onPress={onDismiss} />
          <Button small kind="quiet" icon={why ? "expand-less" : "help-outline"} label={tr("learn.why")} onPress={() => setWhy(!why)} />
        </View>
      )}
    </View>
  );
}

function describe(item: Insight, i18n: ReturnType<typeof useI18n>) {
  const { t: tr, date, docLabel } = i18n;
  const p = item.params;
  const d = (iso: string) => date(iso, false);
  if (item.kind === "repeating_bill") {
    return {
      headline: tr("learn.repeating.headline", { title: p.title, n: p.dates.length }),
      offer: tr("learn.repeating.offer", { date: d(p.next), amount: item.proposal.amount ? ` (${money(Number(item.proposal.amount))})` : "" }),
      evidence: [tr("learn.repeating.evidence", { dates: p.dates.map(d).join(" · "), days: p.every_days })],
      accept: tr("learn.repeating.accept"),
    };
  }
  if (item.kind === "late_payment") {
    return {
      headline: tr("learn.late.headline", { title: p.title, late: p.late, of: p.of, days: p.avg_days_late }),
      offer: tr("learn.late.offer", { remind: d(p.remind), due: d(p.due) }),
      evidence: (p.paid as { due: string; paid: string }[]).map((x) => tr("learn.late.evidence", { due: d(x.due), paid: d(x.paid) })),
      accept: tr("learn.late.accept"),
    };
  }
  const names = (p.members as string[]).map((n) => n.split(" ")[0]).join(i18n.lang === "ar" ? "، " : ", ");
  const raw = docLabel(p.doc_type);
  const label = i18n.lang === "en" && !raw.startsWith("Emirates") ? raw.toLowerCase() : raw;
  return {
    headline: tr("learn.renewal.headline", { doc: label, days: p.lead_days }),
    offer: tr(p.late_by > 0 ? "learn.renewal.offerLate" : "learn.renewal.offer", { late: p.late_by, names, doc: label, expiry: d(p.earliest_expiry), start: d(p.start), lead: p.lead_days, buffer: p.buffer_days }),
    evidence: [tr("learn.renewal.evidence", { title: p.past_title, started: d(p.past_started), done: d(p.past_done) })],
    accept: tr("learn.renewal.accept"),
  };
}
