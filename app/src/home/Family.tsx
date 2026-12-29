import type { MemberOverview } from "../lib";
import { useI18n } from "../i18n";
import { Avatar, Button, Icon, IconName, Status, styles, T, useTheme } from "../ui";
import React from "react";
import { View } from "react-native";

import { PrepareButton, type PrepareState } from "./Prepare";

export const DOC_ICON: Record<string, IconName> = {
  passport: "badge", residence_visa: "article", emirates_id: "credit-card", health_insurance: "health-and-safety",
  driving_licence: "directions-car", vehicle_insurance: "shield", vehicle_registration: "description", tenancy_contract: "home",
};

const ORDER = ["self", "spouse", "child", "parent", "other"];

export function sortMembers(people: MemberOverview[]): MemberOverview[] {
  return people.slice().sort((a, b) => ORDER.indexOf(String(a.relationship ?? "other")) - ORDER.indexOf(String(b.relationship ?? "other")));
}

/** The family document wallet: each person, who sponsors their visa, every
 * document with a plain-language status, and SPIDY's next step. */
export function FamilyWallet({ people, onPlan, onPrepare, stateOf, busy }: {
  people: MemberOverview[]; onPlan: (name: string) => void; onPrepare: (name: string) => void;
  stateOf?: (person: MemberOverview) => PrepareState; busy?: boolean;
}) {
  const t = useTheme();
  const { t: tr, tn, lang, docLabel, when, date } = useI18n();
  if (!people.length) return <T muted>{tr("family.empty")}</T>;
  // One filled button in the card: the first person with something to prepare.
  const main = sortMembers(people).find((p) => (p.steps ?? []).length)?.id;
  const byId = Object.fromEntries(people.map((p) => [p.id, p]));
  return (
    <View style={{ gap: 12 }}>
      {sortMembers(people).map((p) => {
        const sponsor = p.sponsor_id ? byId[String(p.sponsor_id)] : null;
        const steps = p.steps ?? [];
        const next = steps[0];
        const first = p.name.split(" ")[0];
        // English shows the server's role words; Arabic maps the relationship.
        const role = lang === "en" && p.role ? p.role : tr(`role.${p.relationship ?? "other"}`);
        return (
          <View key={p.id} style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 16, gap: 12 }}>
            <View style={[styles.row, { gap: 12 }]}>
              <Avatar name={p.name} status={p.severity} />
              <View style={{ flex: 1 }}>
                <T w={800} size={17}>{p.name}</T>
                <T size={13} muted>
                  {role}{sponsor ? ` · ${tr("family.sponsoredBy", { name: sponsor.name.split(" ")[0] })}` : ""}
                </T>
              </View>
            </View>
            <View style={{ gap: 8 }}>
              {p.documents.map((d) => (
                <View key={d.doc_type} style={[styles.row, { gap: 8 }]}>
                  <Icon name={DOC_ICON[d.doc_type] ?? "description"} size={18} color={t.muted} />
                  <T size={15} style={{ flex: 1 }}>{docLabel(d.doc_type, d.label)}</T>
                  <Status status={d.status} label={when(d.days_left)} />
                </View>
              ))}
            </View>
            {next ? (
              <View style={{ backgroundColor: t.panel, borderRadius: t.radiusInner, padding: 12, gap: 4, borderWidth: 1, borderColor: t.line }}>
                <View style={[styles.row, { gap: 8 }]}>
                  <Icon name="flag" size={16} color={t.muted} />
                  <T w={800} size={14} style={{ flex: 1 }}>
                    {tr("family.next", { action: lang === "en" ? next.action : tr("family.renew", { doc: docLabel(next.doc_type) }) })}
                  </T>
                </View>
                <T size={13} color={t.muted}>{tr("family.startBy", { date: date(next.start_by) })}</T>
                {/* Planner reasons come from the server in English. */}
                <T size={13} muted style={lang === "ar" ? { writingDirection: "ltr", textAlign: "right" } : undefined}>{next.reason}</T>
                {steps.length > 1 ? <T size={12} muted>{tn("family.moreSteps", steps.length - 1)}</T> : null}
              </View>
            ) : (
              <View style={[styles.row, { gap: 8 }]}>
                <Icon name="check-circle" size={18} color={t.ok} />
                <T w={700} size={14} color={t.ok}>{tr("family.allGood")}</T>
              </View>
            )}
            <View style={styles.wrap}>
              <Button small kind="ghost" icon="help-outline" label={tr("family.why")} onPress={() => onPlan(p.name)} />
              {next ? <PrepareButton small kind={p.id === main ? "primary" : "ghost"} state={stateOf?.(p)} disabled={busy} label={tr("family.prepare", { name: first })} onPress={() => onPrepare(p.name)} /> : null}
            </View>
          </View>
        );
      })}
    </View>
  );
}
