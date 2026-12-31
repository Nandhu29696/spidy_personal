/**
 * "SPIDY caught this": the family's renewals that depend on each other, in
 * the order they can be done. A dependant's visa waits for the sponsor's, and
 * a document waits for the one it needs (the passport before the visa, the
 * insurance before the registration). Worked out by the planner's rules from
 * the family's documents, not by a model; the words are composed here in
 * English or Arabic. Preparing renewals goes through the usual approval.
 */
import React from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { SIMPLE, type MemberOverview } from "../lib";
import { AiTag } from "../screens/Trust";
import { Avatar, Button, Card, Icon, Status, styles, T, useTheme } from "../ui";
import { ChainNode, familyChains, GateFact } from "./chain";
import { PrepareButton, type PrepareState } from "./Prepare";

const first = (name: string) => name.split(" ")[0];

export function Caught({ people, onPrepare, onWhy, stateOf, busy, tight }: {
  people: MemberOverview[]; onPrepare: (name: string) => void; onWhy: (name: string) => void;
  /** How far each person's renewals are prepared; `busy` while SPIDY is answering anything. */
  stateOf?: (person: MemberOverview) => PrepareState; busy?: boolean;
  /** A low window: smaller buttons and no introduction, so Home fits on one screen. */
  tight?: boolean;
}) {
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr, when } = i18n;
  // In an English sentence a document is a common noun: "Omar's health insurance".
  const docLabel = (type: string) => {
    const label = i18n.docLabel(type);
    return i18n.lang === "en" && type !== "emirates_id" ? label.charAt(0).toLowerCase() + label.slice(1) : label;
  };
  const found = familyChains(people);
  const chain = found.main;
  if (!chain) return null;

  const and = (names: string[]) =>
    names.length < 2 ? names.join("") : `${names.slice(0, -1).join(i18n.lang === "ar" ? "، " : ", ")}${tr("caught.and")}${names[names.length - 1]}`;
  const docOf = (n: ChainNode) => tr("caught.of", { name: first(n.member.name), doc: docLabel(n.step.doc_type) });
  const gateLine = (g: GateFact, other: boolean) =>
    tr(other ? "caught.other" : "caught.gateFact", {
      name: first(g.member.name), gate: docLabel(g.gate), doc: docLabel(g.gated), when: when(g.days_left),
    });

  // The person to start with: the sponsor others wait for, or whoever owns the first step.
  const lead = found.sponsors[0]?.sponsor ?? chain.stages[0][0].member;
  const facts = [
    ...found.sponsors.map((f) => tr(f.dependants.length > 1 ? "caught.sponsorFact" : "caught.sponsorFactOne",
      { names: and(f.dependants.map((d) => first(d.name))), sponsor: first(f.sponsor.name) })),
    ...found.gates.map((g) => gateLine(g, false)),
  ].slice(0, SIMPLE ? 0 : 3);
  const others = found.otherGates.slice(0, SIMPLE ? 0 : 2).map((g) => gateLine(g, true));

  return (
    <View testID="caught">
      <Card title={tr("caught.title")} icon="account-tree" right={<AiTag small />}>
        <T w={700} size={16} style={{ lineHeight: 23 }}>
          {chain.people > 1
            ? tr("caught.headline", { n: chain.nodes.length, people: chain.people })
            : tr("caught.headlineOne", { n: chain.nodes.length })}
        </T>
        {tight ? null : <T size={13} muted style={{ lineHeight: 19 }}>{tr("caught.sub")}</T>}

        {/* The short view leaves these out: each step below says what it waits for. */}
        {facts.length ? <View style={{ gap: 8 }}>
          {facts.map((line, k) => (
            <View key={k} style={[styles.row, { gap: 8, alignItems: "flex-start" }]}>
              <Icon name="link" size={17} color={t.muted} />
              <T size={14} style={{ flex: 1, lineHeight: 21 }}>{line}</T>
            </View>
          ))}
        </View> : null}

        <View testID="caught-order" style={{ gap: 0, marginTop: 4 }}>
          {chain.stages.map((stage, s) => (
            <View key={s} style={[styles.row, { alignItems: "stretch", gap: 12 }]}>
              <View style={{ alignItems: "center", width: 28 }}>
                <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center",
                  backgroundColor: s === 0 ? t.accent : t.panel2, borderWidth: 1, borderColor: s === 0 ? t.accent : t.lineStrong }}>
                  <T w={800} size={13} color={s === 0 ? t.onAccent : t.text}>{String(s + 1)}</T>
                </View>
                {s < chain.stages.length - 1 ? <View style={{ flex: 1, width: 2, backgroundColor: t.line, marginVertical: 2 }} /> : null}
              </View>
              <View style={{ flex: 1, gap: 8, paddingBottom: s < chain.stages.length - 1 ? 12 : 0 }}>
                <T w={700} size={12} color={s === 0 ? t.accent : t.muted} label style={{ marginTop: 4 }}>
                  {s === 0 ? tr("caught.stageNow") : tr("caught.stageAfter", { n: s })}
                </T>
                {stage.map((n) => (
                  <View key={n.key} testID={`caught-step-${first(n.member.name).toLowerCase()}-${n.step.doc_type}`}
                    style={{ gap: 2 }}>
                    <View style={[styles.row, { gap: 8 }]}>
                      <Avatar name={n.member.name} size={26} />
                      {/* On the narrowest phones the status drops under the name instead of running off the edge. */}
                      <View style={{ flex: 1, flexDirection: "row", flexWrap: "wrap", alignItems: "center",
                        justifyContent: "space-between", columnGap: 10, rowGap: 2 }}>
                        <T w={700} size={14} style={{ flexShrink: 1 }}>{docOf(n)}</T>
                        <Status status={n.status} label={when(n.days_left, true)} />
                      </View>
                    </View>
                    {n.waits.length ? (
                      <T size={12} muted style={{ marginStart: 36 }}>
                        {tr("caught.after", { what: and(n.waits.map((w) => docOf(found.byKey[w]))) })}
                      </T>
                    ) : null}
                  </View>
                ))}
              </View>
            </View>
          ))}
        </View>

        {others.map((line, k) => (
          <T key={k} size={13} muted style={{ lineHeight: 20 }}>{line}</T>
        ))}

        <View testID="caught-actions" style={styles.wrap}>
          <PrepareButton small={tight} state={stateOf?.(lead)} disabled={busy} label={tr("caught.prepare", { name: first(lead.name) })} onPress={() => onPrepare(lead.name)} />
          <Button small={tight} kind="ghost" icon={tight ? undefined : "help-outline"} label={tr("caught.why")} onPress={() => onWhy(lead.name)} />
        </View>
        <T size={12} muted>{tr("caught.approval")}</T>
      </Card>
    </View>
  );
}
