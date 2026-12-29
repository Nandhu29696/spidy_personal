// Notification settings (Screen 17, "Set quiet hours and channels"; §14.10,
// §18.5; ADR 0027). The in-app feed is always on. Phone alerts and the daily
// summary are kept as choices now and take effect when push exists (W51); the
// card says so instead of pretending.
import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import type { NotificationPreferences, SpidyClient } from "../lib";
import { Button, Card, Icon, IconName, styles, T, Tag, Toggle, useTheme } from "../ui";
import { ErrorLine, Field, useLoad, useToast } from "./kit";

const PATH = "/me/notification-preferences";
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

function Line({ icon, title, sub, trail }: { icon: IconName; title: string; sub?: string; trail?: React.ReactNode }) {
  const t = useTheme();
  return (
    <View style={[styles.row, { gap: 12, alignItems: "flex-start", paddingVertical: 6 }]}>
      <Icon name={icon} size={19} color={t.muted} />
      <View style={{ flex: 1, gap: 2 }}>
        <T w={600} size={15}>{title}</T>
        {sub ? <T size={13} muted>{sub}</T> : null}
      </View>
      {trail}
    </View>
  );
}

export function NotificationSettings({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const prefs = useLoad(() => client.get<NotificationPreferences>(PATH), [client]);
  const p = prefs.data;
  const quiet = p?.push.quiet_hours ?? null;
  const [from, setFrom] = useState("22:00");
  const [to, setTo] = useState("07:00");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (quiet) {
      setFrom(quiet.from);
      setTo(quiet.to);
    }
  }, [quiet?.from, quiet?.to]);

  const save = async (body: object, done?: string) => {
    setError(null);
    setBusy(true);
    try {
      await client.send("PATCH", PATH, body);
      await prefs.reload();
      if (done) toast({ text: done });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  const valid = HHMM.test(from) && HHMM.test(to) && from !== to;
  const edited = !!quiet && (from !== quiet.from || to !== quiet.to);
  const later = (available?: boolean) => (available ? undefined : tr("notifPrefs.later"));

  return (
    <Card title={tr("notifPrefs.title")} icon="notifications">
      {!p ? <ErrorLine text={prefs.error} /> : (
        <View style={{ gap: 6 }}>
          <Line icon="inbox" title={tr("notifPrefs.inApp")} sub={tr("notifPrefs.inAppSub")}
            trail={<Tag label={tr("privacy.on")} color={t.ok} />} />
          <Line icon="phone-android" title={tr("notifPrefs.push")} sub={later(p.push.available)}
            trail={<Toggle value={p.push.enabled} disabled={busy} accessibilityLabel={tr("notifPrefs.push")}
              onValueChange={(v) => save({ push: { enabled: v } })} />} />
          <Line icon="bedtime" title={tr("notifPrefs.quiet")} sub={tr("notifPrefs.quietSub")}
            trail={<Toggle value={!!quiet} disabled={busy} accessibilityLabel={tr("notifPrefs.quiet")}
              onValueChange={(v) => save({ push: { quiet_hours: v ? { from: valid ? from : "22:00", to: valid ? to : "07:00" } : null } })} />} />
          {quiet ? (
            <View style={{ gap: 8, paddingStart: 31 }}>
              <View style={[styles.wrap, { gap: 10 }]}>
                <Field label={tr("notifPrefs.from")} value={from} onChange={setFrom} placeholder="22:00" ltr
                  keyboard="numbers-and-punctuation" testId="quiet-from" />
                <Field label={tr("notifPrefs.to")} value={to} onChange={setTo} placeholder="07:00" ltr
                  keyboard="numbers-and-punctuation" testId="quiet-to" />
              </View>
              {!valid ? <T size={12} color={t.expired}>{tr("notifPrefs.timeHint")}</T> : null}
              {edited ? (
                <Button small icon="save" label={tr("notifPrefs.saveQuiet")} disabled={!valid} busy={busy}
                  onPress={() => save({ push: { quiet_hours: { from, to } } }, tr("notifPrefs.saved"))} />
              ) : null}
              {p.push.quiet_now ? (
                <T size={13} color={t.muted}>{tr("notifPrefs.quietNow", { to: quiet.to })}</T>
              ) : null}
            </View>
          ) : null}
          <Line icon="summarize" title={tr("notifPrefs.digest")}
            sub={[tr("notifPrefs.digestSub"), later(p.digest.available)].filter(Boolean).join(" ")}
            trail={<Toggle value={p.digest.enabled} disabled={busy} accessibilityLabel={tr("notifPrefs.digest")}
              onValueChange={(v) => save({ digest: { enabled: v } })} />} />
          <ErrorLine text={error} />
        </View>
      )}
    </Card>
  );
}
