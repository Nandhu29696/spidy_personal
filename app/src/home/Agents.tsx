/**
 * "SPIDY's agents": who does what, how a request moves through them, and a
 * question to try with each specialist. Opened from Ask SPIDY on Home and from
 * More. A centred dialog on wide screens, full screen on phones, like the
 * approval sheet. "Try it" closes the sheet and asks the question on Home, so
 * the answer and every agent's step appear in Ask SPIDY.
 *
 * The roles match the backend: the four core agents see every request, and
 * each tool belongs to one specialist (app/tools/*.py, `agent=`).
 */
import React, { useEffect, useRef } from "react";
import { Modal, Platform, ScrollView, useWindowDimensions, View } from "react-native";

import { useI18n } from "../i18n";
import { tripDates } from "../lib";
import { agentColor, Button, Card, Icon, IconButton, IconName, Logo, styles, T, useTheme } from "../ui";

type Agent = { key: string; icon: IconName; tryIt?: boolean };

const CORE: Agent[] = [
  { key: "listener", icon: "hearing" },
  { key: "guardian", icon: "shield" },
  { key: "memory", icon: "psychology" },
  { key: "spidy", icon: "auto-awesome" },
];

const SPECIALISTS: Agent[] = [
  { key: "planner", icon: "account-tree", tryIt: true },
  { key: "doer", icon: "task-alt", tryIt: true },
  { key: "email", icon: "mail", tryIt: true },
  { key: "travel", icon: "flight", tryIt: true },
  { key: "weather", icon: "wb-sunny", tryIt: true },
  { key: "news", icon: "article", tryIt: true },
  { key: "notifier", icon: "notifications", tryIt: true },
  { key: "scout", icon: "travel-explore", tryIt: true },
  { key: "watcher", icon: "visibility" },
  { key: "reader", icon: "document-scanner" },
];

export const AGENT_COUNT = { core: CORE.length, specialists: SPECIALISTS.length };

function AgentRow({ a, question, onTry }: { a: Agent; question?: string; onTry?: (q: string) => void }) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const color = agentColor(t, a.key);
  const approval = tr(`agents.list.${a.key}.approval`);
  const hint = tr(`agents.list.${a.key}.hint`);
  return (
    <View testID={`agent-${a.key}`} style={[styles.row, { alignItems: "flex-start", gap: 12, paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.line }]}>
      <View style={{ width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center", backgroundColor: t.panel2, borderWidth: 1, borderColor: color }}>
        <Icon name={a.icon} size={20} color={color} />
      </View>
      <View style={{ flex: 1, gap: 4 }}>
        <T w={800} size={15}>{tr(`agent.${a.key}`)}</T>
        <T size={14} style={{ lineHeight: 21 }}>{tr(`agents.list.${a.key}.what`)}</T>
        {approval.startsWith("agents.") ? null : (
          <View style={[styles.row, { gap: 8, alignItems: "flex-start" }]}>
            <Icon name="verified-user" size={14} color={t.muted} />
            <T size={12} muted style={{ flex: 1 }}>{approval}</T>
          </View>
        )}
        {question && onTry ? (
          <View style={[styles.row, { flexWrap: "wrap", gap: 8, marginTop: 4 }]}>
            <Button small kind="quiet" icon="play-arrow" label={tr("agents.tryIt")} onPress={() => onTry(question)} />
            <T size={12} muted style={{ flexShrink: 1, minWidth: 140 }}>{rtl ? `«${question}»` : `“${question}”`}</T>
          </View>
        ) : hint.startsWith("agents.") ? null : <T size={12} muted>{hint}</T>}
      </View>
    </View>
  );
}

export function AgentsSheet({ wide, today, onTry, onClose }: {
  wide: boolean;
  /** The household's today, for the trip question's dates. */
  today?: string;
  onTry: (question: string) => void;
  onClose: () => void;
}) {
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr } = i18n;
  const title = useRef<View>(null);
  const trip = tripDates(today);

  const question = (a: Agent): string | undefined => {
    if (!a.tryIt) return undefined;
    if (a.key === "travel") return tr("ask.trip", { from: i18n.date(trip.from, false), to: i18n.date(trip.to, false) });
    const q = tr(`agents.list.${a.key}.try`);
    return q.startsWith("agents.") ? undefined : q;
  };

  useEffect(() => {
    const timer = setTimeout(() => (title.current as any)?.focus?.(), 50);
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (Platform.OS !== "web" || typeof document === "undefined") return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const steps = i18n.list("agents.how");
  const content = (
    <View style={{ gap: 16 }}>
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <View style={{ flex: 1, gap: 8 }}>
          {/* Focus moves here when the sheet opens, for screen readers; no ring is drawn for it. */}
          <View ref={title} accessibilityRole="header" {...({ tabIndex: -1 } as any)} style={Platform.OS === "web" ? ({ outlineStyle: "none" } as any) : undefined}>
            <T w={800} size={22}>{tr("agents.title")}</T>
          </View>
          <T size={14} muted style={{ lineHeight: 21 }}>{tr("agents.intro")}</T>
        </View>
        <IconButton icon="close" label={tr("agents.close")} onPress={onClose} />
      </View>

      <View testID="agents-how" style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, borderWidth: 1, borderColor: t.line, padding: 16, gap: 8 }}>
        <T w={800} size={12} muted label>{tr("agents.howTitle")}</T>
        {steps.map((s, k) => (
          <View key={k} style={[styles.row, { alignItems: "flex-start", gap: 8 }]}>
            <View style={{ width: 24, height: 24, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: t.panel2 }}>
              <T w={800} size={12} muted>{k + 1}</T>
            </View>
            <T size={14} style={{ flex: 1, lineHeight: 21 }}>{s}</T>
          </View>
        ))}
      </View>

      <View>
        <T w={800} size={12} muted label>{tr("agents.coreTitle")}</T>
        {CORE.map((a) => <AgentRow key={a.key} a={a} />)}
      </View>
      <View>
        <T w={800} size={12} muted label>{tr("agents.specialistsTitle")}</T>
        {SPECIALISTS.map((a) => <AgentRow key={a.key} a={a} question={question(a)} onTry={onTry} />)}
      </View>
      <T size={12} muted>{tr("agents.footnote")}</T>
    </View>
  );

  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      {wide ? (
        <View style={{ flex: 1, backgroundColor: t.scrim, alignItems: "center", justifyContent: "center", padding: 24 }}>
          <View testID="agents-sheet" accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true } as any)}
            style={{ width: 640, maxWidth: "100%", maxHeight: "92%", ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong }}>
            <ScrollView contentContainerStyle={{ padding: 24 }}>{content}</ScrollView>
          </View>
        </View>
      ) : (
        <View testID="agents-sheet" accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true } as any)} style={{ flex: 1, backgroundColor: t.bg }}>
          <ScrollView contentContainerStyle={{ padding: 16, paddingTop: 24, paddingBottom: 64 }}>{content}</ScrollView>
        </View>
      )}
    </Modal>
  );
}

/** The card on More that opens the sheet. */
export function AgentsCard({ onOpen }: { onOpen: () => void }) {
  const { t: tr } = useI18n();
  const phone = useWindowDimensions().width < 640;
  const open = <Button small icon="groups" label={tr("agents.open")} onPress={onOpen} block={phone} />;
  return (
    <View testID="agents-card">
      <Card>
        <View style={[styles.row, { gap: phone ? 14 : 20 }]}>
          <Logo size={56} />
          <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
            <T w={700} size={18} accessibilityRole="header">{tr("agents.title")}</T>
            <T size={14} muted>{tr("agents.cardBody", { core: AGENT_COUNT.core, specialists: AGENT_COUNT.specialists })}</T>
          </View>
          {phone ? null : <View>{open}</View>}
        </View>
        {phone ? open : null}
      </Card>
    </View>
  );
}
