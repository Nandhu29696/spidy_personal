/**
 * SPIDY's answer on Home when it asked for an approval: what it prepared, that nothing has been done yet, and the way
 * to the approval. The approval card on the same page has every detail, so the answer does not repeat them.
 */
import React from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { approvalState, type PendingAction, type ReplyApproval } from "../lib";
import { isArabic, opening } from "../lib/reply";
import { Button, Icon, Reply, styles, T, useTheme } from "../ui";

const PACK = "prepare_renewal_pack";

export function Answer({ text, approvals, actions, onSee }: {
  /** The reply without its list of waiting approvals. */
  text: string; approvals: ReplyApproval[]; actions: PendingAction[]; onSee: () => void;
}) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const states = [...new Set(approvals.map((a) => approvalState(a, actions)))];
  let words = text;
  if (approvals.every((a) => a.tool_id === PACK)) {
    const name = approvals.length === 1 ? actions.find((a) => a.id === approvals[0].id)?.args?.member : undefined;
    const said = opening(text);
    // Home asks in English for every language: an answer in another language than the screen's is said in the screen's own words.
    const fits = said !== null && isArabic(said) === rtl;
    words = fits || !name ? said ?? text : tr("caught.ready", { name: String(name).split(" ")[0] });
  }
  return (
    <View style={{ gap: 8 }}>
      <Reply text={words} size={16} />
      {states.map((state) => (state === "waiting" ? (
        <T key={state} size={14} muted>{tr("caught.notYet")}</T>
      ) : (
        <View key={state} testID={`answer-${state}`} style={[styles.row, { gap: 8 }]}>
          <Icon name={state === "approved" ? "check-circle" : "info-outline"} size={18} color={state === "approved" ? t.ok : t.muted} />
          <T size={14} w={600} color={state === "approved" ? t.ok : undefined} style={{ flex: 1 }}>{tr(`chat.approvalState.${state}`)}</T>
        </View>
      )))}
      {states.includes("waiting") ? (
        <View style={styles.wrap}><Button small icon="verified-user" label={tr("caught.review")} onPress={onSee} /></View>
      ) : null}
    </View>
  );
}
