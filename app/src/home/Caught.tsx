/**
 * "SPIDY caught this": the family's renewals that depend on each other, as a map. One line for each person, one
 * station for each document, in the order they can be done. A dependant's visa waits for the sponsor's, and a
 * document waits for the one it needs (the passport before the visa, the insurance before the registration).
 * Worked out by the planner's rules from the family's documents, not by a model; the words are composed here in
 * English or Arabic. Preparing renewals goes through the usual approval.
 */
import React, { useState } from "react";
import { Platform, ScrollView, View } from "react-native";
import Svg, { Circle, G, Path } from "react-native-svg";

import { useI18n } from "../i18n";
import { type MemberOverview } from "../lib";
import { AiTag } from "../screens/Trust";
import { Avatar, Button, Card, Icon, Status, statusColor, styles, T, usePersonColor, useTheme } from "../ui";
import { Chain, ChainNode, familyChains, FamilyChains } from "./chain";
import { sortMembers } from "./Family";
import { mapLayout, mapPeople, readingOrder, RING } from "./map";
import { PrepareButton, type PrepareState } from "./Prepare";

const first = (name: string) => name.split(" ")[0];
/** Narrower than this inside the card, the map runs down the page. */
const TALL_BELOW = 680;

/** The words on the map, for the eye and for a screen reader. */
function useWords(found: FamilyChains, steps: number) {
  const i18n = useI18n();
  const { t: tr, when } = i18n;
  // In an English sentence a document is a common noun: "Omar's health insurance".
  const doc = (type: string) => {
    const label = i18n.docLabel(type);
    return i18n.lang === "en" && type !== "emirates_id" ? label.charAt(0).toLowerCase() + label.slice(1) : label;
  };
  const and = (names: string[]) =>
    names.length < 2 ? names.join("") : `${names.slice(0, -1).join(i18n.lang === "ar" ? "، " : ", ")}${tr("caught.and")}${names[names.length - 1]}`;
  const of = (n: ChainNode) => tr("caught.of", { name: first(n.member.name), doc: doc(n.step.doc_type) });
  const after = (n: ChainNode) => and(n.waits.map((w) => of(found.byKey[w])));
  const stage = (s: number) => tr(s === 0 ? "caught.stageNow" : s === steps - 1 ? "caught.stageLast" : "caught.stageThen");
  return {
    of, after, stage, due: (n: ChainNode) => when(n.days_left, true),
    spoken: (n: ChainNode) => tr(n.waits.length ? "caught.spokenAfter" : "caught.spoken",
      { n: n.stage + 1, doc: of(n), when: when(n.days_left, true), what: after(n) }),
    needs: (n: ChainNode, sponsor: ChainNode) => tr("caught.needs", { name: first(n.member.name), sponsor: first(sponsor.member.name) }),
  };
}

const HIDDEN = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants", "aria-hidden": true } as const;
const LIST = { role: "list" } as const;

/** One document in the list a screen reader hears; what is drawn for the eye is `children`. */
function Item({ said, id, style, children }: { said: string; id: string; style: object; children: React.ReactNode }) {
  return (
    <View testID={id} role="listitem" accessible={Platform.OS !== "web"} accessibilityLabel={Platform.OS === "web" ? undefined : said} style={style}>
      {Platform.OS === "web" ? <T size={13} style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", opacity: 0.01 }} numberOfLines={1}>{said}</T> : null}
      <View {...(Platform.OS === "web" ? { "aria-hidden": true } : null)} style={style && "flexDirection" in style ? { flex: 1, flexDirection: "row", gap: 8 } : undefined}>{children}</View>
    </View>
  );
}

const itemId = (n: ChainNode) => `caught-step-${first(n.member.name).toLowerCase()}-${n.step.doc_type}`;

/** On a wide card: a line across for each person, the steps as columns. */
function WideMap({ chain, found, order, width }: { chain: Chain; found: FamilyChains; order: string[]; width: number }) {
  const t = useTheme();
  const { t: tr, rtl, docLabel } = useI18n();
  const color = usePersonColor();
  const words = useWords(found, Math.max(...chain.nodes.map((n) => n.stage)) + 1);
  const about = (text: string, size: number) => Math.ceil(text.length * size * 0.52);
  const widest = Math.max(...chain.nodes.map((n) => Math.max(about(docLabel(n.step.doc_type), 15), about(words.due(n), 13.5))));
  const map = mapLayout(chain, found.byKey, order, width, widest, (n, s) => about(words.needs(n, s), 13));
  const ring = (n: ChainNode) => (n.status === "expired" ? t.expired : color(n.member.name));
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={map.width > width} scrollEnabled={map.width > width}
      style={{ marginTop: 2 }} contentContainerStyle={{ width: map.width }}>
      <View testID="caught-order" {...LIST} accessibilityLabel={tr("caught.map")} style={{ width: map.width, height: map.height + (rtl ? 8 : 0) }}>
        <View {...HIDDEN} style={{ position: "absolute", top: 0, left: 0 }}>
          <Svg width={map.width} height={map.height}>
            {/* In Arabic the map runs from the right. */}
            <G transform={rtl ? `matrix(-1 0 0 1 ${map.width} 0)` : undefined}>
              {map.lines.map((l) => <Path key={l.member.id} d={`M${l.from} ${l.y}H${l.to}`} stroke={color(l.member.name)} strokeWidth={8} fill="none" />)}
              {map.links.map((l) => <Path key={l.from.key} d={l.path} stroke={color(l.from.member.name)} strokeWidth={3} strokeDasharray="7 5" fill="none" />)}
              {map.stations.map((s) => (
                <React.Fragment key={s.node.key}>
                  <Circle cx={s.x} cy={s.y} r={RING} fill={s.node.stage === 0 ? ring(s.node) : t.panel} stroke={ring(s.node)} strokeWidth={4} />
                  {s.node.stage === 0 ? <Circle cx={s.x} cy={s.y} r={4} fill={t.panel} /> : null}
                </React.Fragment>
              ))}
            </G>
          </Svg>
        </View>
        <View {...HIDDEN}>
          {map.headers.map((h) => (
            <T key={h.n} size={13.5} muted numberOfLines={1} style={{ position: "absolute", top: 0, start: h.x }}>
              {tr("caught.column", { n: h.n, stage: words.stage(h.n - 1) })}
            </T>
          ))}
          {map.lines.map((l) => (
            <View key={l.member.id} style={[styles.row, { position: "absolute", start: 0, top: l.y - 14, width: 128, gap: 10 }]}>
              <Avatar name={l.member.name} />
              <T w={600} size={15} numberOfLines={1} style={{ flexShrink: 1 }}>{first(l.member.name)}</T>
            </View>
          ))}
          {map.texts.map((x) => (
            <T key={x.node.key} size={13} muted numberOfLines={1} style={{ position: "absolute", top: x.y, start: x.x }}>{words.needs(x.node, x.sponsor)}</T>
          ))}
        </View>
        {map.stations.map((s) => (
          <Item key={s.node.key} id={itemId(s.node)} said={words.spoken(s.node)}
            style={{ position: "absolute", start: s.x - RING, maxWidth: s.width, ...(s.above ? { bottom: map.height + (rtl ? 8 : 0) - s.textY - 37 } : { top: s.textY }) }}>
            <T w={600} size={15} style={{ lineHeight: rtl ? 22 : 19.5 }}>{docLabel(s.node.step.doc_type)}</T>
            <T w={600} size={13.5} color={statusColor(t, s.node.status)} style={{ lineHeight: rtl ? 20 : 17.5 }}>{words.due(s.node)}</T>
          </Item>
        ))}
      </View>
    </ScrollView>
  );
}

/** On a phone: the lines run down the start side, one document to a row. */
function TallMap({ chain, found, order }: { chain: Chain; found: FamilyChains; order: string[] }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const color = usePersonColor();
  const words = useWords(found, Math.max(...chain.nodes.map((n) => n.stage)) + 1);
  const nodes = readingOrder(chain, found.byKey);
  const people = mapPeople(chain, order);
  const between = people.length > 3 ? 20 : 27;
  const lane = (n: ChainNode) => 13 + between * people.findIndex((p) => p.id === n.member.id);
  const gutter = 13 + between * (people.length - 1) + 16;
  const rowsOf = people.map((p) => nodes.flatMap((n, i) => (n.member.id === p.id ? [i] : [])));
  const AT = 24; // a station's centre, from the top of its row
  const ring = (n: ChainNode) => (n.status === "expired" ? t.expired : color(n.member.name));
  // A link leaves the sponsor's line just above the row of the document that waits.
  const links = nodes.flatMap((n, i) => n.waits.map((w) => found.byKey[w]).filter((w) => w.member.id !== n.member.id).map((from) => {
    const last = Math.max(...rowsOf[people.findIndex((p) => p.id === from.member.id)]);
    return { n, i, from, dx: lane(n) - lane(from), dashedFrom: last < i ? last : null };
  }));
  return (
    <View testID="caught-order" {...LIST} accessibilityLabel={tr("caught.map")}>
      {nodes.map((n, i) => (
        <Item key={n.key} id={itemId(n)} said={words.spoken(n)} style={{ flexDirection: "row", minHeight: 66 }}>
          <View style={{ width: gutter }}>
            {people.map((p, k) => {
              const [top, end] = [Math.min(...rowsOf[k]), Math.max(...rowsOf[k])];
              if (i < top || i > end || top === end) return null;
              return <View key={p.id} style={{ position: "absolute", start: 13 + between * k - 4, width: 8, backgroundColor: color(p.name),
                top: i === top ? AT : 0, ...(i === end ? { height: AT } : { bottom: 0 }) }} />;
            })}
            {links.filter((l) => l.dashedFrom !== null && i >= l.dashedFrom && i < l.i).map((l) => (
              <View key={`${l.n.key}-run`} style={{ position: "absolute", start: lane(l.from) - 1.5, width: 0, borderStartWidth: 3, borderStyle: "dashed",
                borderColor: color(l.from.member.name), top: i === l.dashedFrom ? AT + RING : 0, bottom: i === l.i - 1 ? Math.max(0, Math.abs(l.dx) - AT) : 0 }} />
            ))}
            {links.filter((l) => l.i === i).map((l) => {
              const d = Math.abs(l.dx), from = l.dx > 0 ? 2 : d + 2;
              return (
                <View key={l.from.key} style={{ position: "absolute", top: AT - d - 2, start: Math.min(lane(n), lane(l.from)) - 2 }}>
                  <Svg width={d + 4} height={d + 4}>
                    <G transform={rtl ? `matrix(-1 0 0 1 ${d + 4} 0)` : undefined}>
                      <Path d={`M${from} 2l${l.dx} ${d}`} stroke={color(l.from.member.name)} strokeWidth={3} strokeDasharray="7 5" fill="none" />
                    </G>
                  </Svg>
                </View>
              );
            })}
            <View style={{ position: "absolute", start: lane(n) - 13, top: AT - 13, width: 26, height: 26, borderRadius: 13, borderWidth: 4,
              borderColor: ring(n), backgroundColor: n.stage === 0 ? ring(n) : t.panel, alignItems: "center", justifyContent: "center" }}>
              {n.stage === 0 ? <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: t.panel }} /> : null}
            </View>
          </View>
          <View style={{ flex: 1, paddingTop: 12, paddingBottom: 6 }}>
            <T w={600} size={14} style={{ lineHeight: rtl ? 22 : 18.2 }}>{words.of(n).replace(/^./, (c) => c.toUpperCase())}</T>
            <T size={12.5} muted style={{ lineHeight: rtl ? 20 : 16.9 }}>
              {tr("caught.step", { n: n.stage + 1, stage: n.waits.length ? tr("caught.after", { what: words.after(n) }) : words.stage(0) })}
            </T>
          </View>
          <View style={{ paddingTop: 12, maxWidth: "36%" }}><Status status={n.status} label={words.due(n)} size={12.5} /></View>
        </Item>
      ))}
    </View>
  );
}

export function Caught({ people, onPrepare, onWhy, stateOf, busy }: {
  people: MemberOverview[]; onPrepare: (name: string) => void; onWhy: (name: string) => void;
  /** How far each person's renewals are prepared; `busy` while SPIDY is answering anything. */
  stateOf?: (person: MemberOverview) => PrepareState; busy?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [width, setWidth] = useState(0);
  const found = familyChains(people);
  const chain = found.main;
  if (!chain) {
    if (!people.length || people.some((p) => (p.steps ?? []).length)) return null;
    return (
      <View testID="caught-clear">
        <Card title={tr("caught.title")} right={<AiTag small />}>
          <View style={styles.row}>
            <Icon name="check-circle" size={20} color={t.ok} />
            <T size={15} style={{ flex: 1 }}>{tr("caught.upToDate")}</T>
          </View>
        </Card>
      </View>
    );
  }
  // The person to start with: the sponsor others wait for, or whoever owns the first step.
  const lead = found.sponsors[0]?.sponsor ?? chain.stages[0][0].member;
  const order = sortMembers(people).map((p) => p.id);
  const wide = width >= TALL_BELOW;
  const headline = chain.people > 1
    ? tr("caught.headline", { n: chain.nodes.length, people: chain.people })
    : tr("caught.headlineOne", { n: chain.nodes.length });

  return (
    <View testID="caught">
      <Card>
        <View testID="caught-head" onLayout={(e) => setWidth(Math.floor(e.nativeEvent.layout.width))} style={{ gap: 4 }}>
          <View style={[styles.row, { gap: 12, alignItems: "baseline" }]}>
            <T w={700} size={18} accessibilityRole="header" style={wide ? undefined : { flex: 1 }}>{tr("caught.title")}</T>
            {wide ? <T size={13} muted style={{ flex: 1 }}>{headline}</T> : null}
            <AiTag small />
          </View>
          {wide ? null : <T size={13} muted>{headline}</T>}
          <T size={13} muted>{tr("caught.sub")}</T>
        </View>

        {wide ? <WideMap chain={chain} found={found} order={order} width={width} /> : <TallMap chain={chain} found={found} order={order} />}

        <View testID="caught-actions" style={wide ? [styles.row, { gap: 16, marginTop: 6 }] : { gap: 8 }}>
          <PrepareButton small block={!wide} state={stateOf?.(lead)} disabled={busy} label={tr("caught.prepare", { name: first(lead.name) })} onPress={() => onPrepare(lead.name)} />
          <Button small block={!wide} kind="ghost" label={tr("caught.why")} onPress={() => onWhy(lead.name)} />
          <T size={13} muted style={wide ? { flex: 1 } : { marginTop: 2 }}>{tr("caught.approval")}</T>
        </View>
      </Card>
    </View>
  );
}
