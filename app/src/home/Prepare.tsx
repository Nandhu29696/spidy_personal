/**
 * "Prepare renewals" from press to result: working at once, then the approval
 * waiting, then "Prepared". The state comes from the approvals themselves, so
 * it is still right after a reload.
 */
import React from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { type MemberOverview, parseTime, type PendingAction } from "../lib";
import { Button, type ButtonKind, Icon, styles, T, useTheme } from "../ui";

export type PrepareState = "idle" | "working" | "waiting" | "prepared";

const PACK = "prepare_renewal_pack";
/** After this long a pack is old news: its renewals can be prepared again. */
const FRESH_MS = 30 * 86400_000;

export const packFor = (actions: PendingAction[], name: string) =>
  actions.find((a) => a.tool_id === PACK && a.args?.member === name);

export function prepareState(person: MemberOverview, working: string | null, pending: PendingAction[], done: PendingAction[], now = Date.now()): PrepareState {
  if (working === person.name) return "working";
  if (packFor(pending, person.name)) return "waiting";
  const covers = (a: PendingAction) => {
    const titles = new Set((a.args?.reminders ?? []).map((r: any) => r.title));
    return (person.steps ?? []).every((s) => titles.has(`${s.action} for ${person.name}`));
  };
  const made = done.some((a) => a.tool_id === PACK && a.args?.member === person.name
    && now - parseTime(a.expires_at).getTime() < FRESH_MS && covers(a));
  return made ? "prepared" : "idle";
}

export function PrepareButton({ state = "idle", label, onPress, small, disabled, kind, block }: {
  state?: PrepareState; label: string; onPress: () => void; small?: boolean; disabled?: boolean; block?: boolean;
  /** "ghost" when another button in the same card is the filled one. */
  kind?: ButtonKind;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  if (state === "prepared") {
    return (
      <View testID="prepared" style={[styles.row, { gap: 8, minHeight: small ? 42 : 48, paddingHorizontal: 8 }]}>
        <Icon name="check-circle" size={small ? 18 : 20} color={t.ok} />
        <T w={700} size={small ? 14 : 15} color={t.ok} accessibilityLiveRegion="polite">{tr("caught.prepared")}</T>
      </View>
    );
  }
  if (state === "waiting") return <Button kind={kind} small={small} block={block} icon="verified-user" label={tr("caught.review")} onPress={onPress} />;
  return <Button kind={kind} small={small} block={block} busy={state === "working"} disabled={disabled}
    label={state === "working" ? tr("caught.preparing") : label} onPress={onPress} />;
}
