// P1 Command Center: a conversation with SPIDY across all Phase 2 agents.
// Each run's steps stream in live (Server-Sent Events on web, polling on
// native), and anything that needs a confirm appears right here. Chats are
// stored (ADR 0034): the list sits beside the thread when wide, behind a
// "Chats" button when compact.
import React, { useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";

import { useI18n } from "../i18n";
import { Button, CommandBar, Icon, IconButton, Orb, Skeleton, styles, T, Tag, TraceTimeline, useTheme, WorkflowGraph } from "../ui";
import { useOnline, useSession } from "../lib";
import { canListen, listenOnce } from "../home/voice";
import { Bell, ConfirmInline, Empty, ErrorLine, useToast, useWide } from "./kit";
import { Approvals, Desk } from "./Shell";
import { AiNote, AiTag } from "./Trust";

/** The stored chats: open one, start a new one, delete one (inline confirm, no undo). */
function ChatList({ desk, onOpened }: { desk: Desk; onOpened?: () => void }) {
  const t = useTheme();
  const { t: tr, tn, date } = useI18n();
  const toast = useToast();
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = desk.conversations;
  const running = desk.runState === "running";

  const open = async (id: string) => {
    setError(null);
    try {
      await desk.openThread(id);
      onOpened?.();
    } catch {
      setError(tr("chat.openFailed"));
    }
  };
  const remove = async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      await desk.removeThread(id);
      setConfirming(null);
      toast({ text: tr("chat.deleted") });
    } catch {
      setError(tr("chat.deleteFailed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: 20, padding: 16, gap: 10 }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name="forum" size={19} color={t.accent} />
        <T w={800} size={15} style={{ flex: 1 }} accessibilityRole="header">{tr("chat.chats")}</T>
        <Button small kind="quiet" icon="add-comment" label={tr("chat.newChat")} disabled={running}
          onPress={() => { desk.newThread(); onOpened?.(); }} />
      </View>
      <T size={12} muted>{tr("chat.chatsNote")}</T>
      <ErrorLine text={error ?? (desk.chatsFailed ? tr("chat.listFailed") : null)} />
      {list === null ? <Skeleton shape="rows" count={3} />
        : !list.length ? <Empty icon="chat-bubble-outline" text={tr("chat.noChats")} />
        : list.map((c, k) => {
          const selected = desk.thread === c.id;
          return (
            <View key={c.id} style={{ gap: 8, borderTopWidth: k ? 1 : 0, borderTopColor: t.line, paddingTop: k ? 8 : 0 }}>
              <View style={[styles.row, { gap: 6 }]}>
                <Pressable onPress={() => open(c.id)} disabled={running} accessibilityRole="button"
                  accessibilityLabel={tr("chat.open", { title: c.title })} accessibilityState={{ selected }}
                  style={({ pressed }) => ({ flex: 1, borderRadius: 12, padding: 8, gap: 2, opacity: pressed ? 0.8 : 1,
                    backgroundColor: selected ? t.accentTint : "transparent" })}>
                  <T w={selected ? 800 : 600} size={14} numberOfLines={1}>{c.title}</T>
                  <T size={12} muted>{[tn("chat.messages", c.messages), tr("chat.lastAt", { date: date(c.last_message_at, false) })].join(" · ")}</T>
                </Pressable>
                <IconButton icon="delete-outline" label={tr("chat.delete", { title: c.title })}
                  onPress={() => setConfirming(confirming === c.id ? null : c.id)} />
              </View>
              {confirming === c.id ? (
                <ConfirmInline text={tr("chat.deleteConfirm")} busy={busy} onConfirm={() => remove(c.id)} onCancel={() => setConfirming(null)} />
              ) : null}
            </View>
          );
        })}
    </View>
  );
}

export function ChatScreen({ desk, deviceNote }: { desk: Desk; deviceNote?: string }) {
  const t = useTheme();
  const { client } = useSession();
  const i18n = useI18n();
  const { t: tr } = i18n;
  const { wide } = useWide();
  const [listening, setListening] = useState(false);
  const [showGraph, setShowGraph] = useState(false);
  const [showList, setShowList] = useState(false);
  const online = useOnline();
  const scroller = useRef<any>(null);
  const running = desk.runState === "running";
  const { startChat } = desk;

  useEffect(() => {
    startChat().catch(() => {});
  }, [startChat]);

  useEffect(() => {
    scroller.current?.scrollToEnd({ animated: true });
  }, [desk.messages.length, desk.steps.length]);

  const mic = canListen()
    ? () => {
        setListening(true);
        listenOnce((text) => desk.run(text), () => setListening(false), i18n.lang);
      }
    : undefined;

  const conversation = (
    <View style={{ gap: 12 }}>
      <AiNote client={client} />
      {desk.threadLoading && !desk.messages.length ? <Skeleton shape="bubbles" count={4} /> : !desk.messages.length ? (
        <View style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: 20, padding: 18, gap: 8 }}>
          <View style={[styles.row, { gap: 8 }]}>
            <Orb size={22} />
            <T w={800} size={16}>{tr("chat.helloTitle")}</T>
          </View>
          <T size={14} muted>{tr("chat.hello")}</T>
        </View>
      ) : null}
      {desk.messages.map((m, k) => {
        const mine = m.role === "user";
        return (
          <View key={k} style={{ alignItems: mine ? "flex-end" : "flex-start" }}>
            <View style={{
              maxWidth: "86%", borderRadius: 18, padding: 12, gap: 4,
              backgroundColor: mine ? t.accentTint : m.failed ? t.expiredTint : t.panel,
              borderWidth: 1, borderColor: mine ? t.accent : t.line,
              borderBottomEndRadius: mine ? 6 : 18, borderBottomStartRadius: mine ? 18 : 6,
            }}>
              {!mine ? (
                <View style={[styles.row, { gap: 6 }]}>
                  <Orb size={14} />
                  <T w={800} size={11} color={t.accent} label>SPIDY</T>
                  <AiTag small />
                </View>
              ) : null}
              <T size={15} style={{ lineHeight: 23 }}>{m.text}</T>
              {m.actionId && desk.pending.some((p) => p.id === m.actionId) ? <T size={12} color={t.violet}>{tr("chat.waitingConfirm")}</T> : null}
            </View>
          </View>
        );
      })}
      {running ? (
        <View style={[styles.row, { gap: 8 }]}>
          <Orb size={16} />
          <T size={13} muted>{tr("chat.thinking")}</T>
        </View>
      ) : null}
    </View>
  );

  const steps = (
    <View style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: 20, padding: 16, gap: 10 }}>
      <View style={[styles.row, { flexWrap: "wrap" }]}>
        <Icon name="timeline" size={19} color={t.accent} />
        <T w={800} size={15} style={{ flex: 1 }}>{tr("ask.how")}</T>
        {desk.transport ? (
          <Tag label={desk.transport === "stream" ? tr("chat.streamed") : tr("chat.polled")}
            color={desk.transport === "stream" ? t.ok : t.muted} tint={t.panel2} icon={desk.transport === "stream" ? "bolt" : "sync"} />
        ) : null}
      </View>
      {desk.meta ? <T mono size={11} muted>{desk.meta}</T> : null}
      {desk.steps.length ? (
        <>
          <Button small kind="quiet" icon="hub" label={showGraph ? tr("ask.hideAgents") : tr("ask.showAgents")} onPress={() => setShowGraph(!showGraph)} />
          {showGraph ? <WorkflowGraph steps={desk.steps} finished={!running && desk.runState !== "waiting"} /> : null}
        </>
      ) : null}
      <TraceTimeline steps={desk.steps} emptyText={tr("chat.noSteps")} />
    </View>
  );

  const composer = (
    <CommandBar onSubmit={desk.run} busy={running} suggestions={i18n.list("chat.suggestions")} onMic={mic} listening={listening}
      placeholder={tr("chat.placeholder")} disabledNote={online ? undefined : tr("chat.needsConnection")} />
  );

  return (
    <View style={{ flex: 1 }}>
      <ScrollView ref={scroller} style={{ flex: 1 }}
        contentContainerStyle={{ padding: wide ? 32 : 16, paddingTop: wide ? 28 : 20, gap: 16, maxWidth: 1240, width: "100%", alignSelf: "center" }}>
        <View style={[styles.row, { gap: 12 }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <T w={800} size={wide ? 30 : 26} accessibilityRole="header">{tr("chat.title")}</T>
            <T size={14} muted>{tr("chat.subtitle")}</T>
          </View>
          {!wide ? (
            <IconButton icon={showList ? (i18n.rtl ? "arrow-forward" : "arrow-back") : "forum"} label={showList ? tr("chat.back") : tr("chat.showChats")}
              active={showList} onPress={() => setShowList(!showList)} />
          ) : null}
          <Bell />
        </View>
        <Approvals desk={desk} deviceNote={deviceNote} />
        {wide ? (
          <View style={{ flexDirection: "row", gap: 20, alignItems: "flex-start" }}>
            <View style={{ width: 280, gap: 16 }}><ChatList desk={desk} /></View>
            <View style={{ flex: 1.2, gap: 16 }}>{conversation}</View>
            <View style={{ flex: 1, gap: 16 }}>{steps}</View>
          </View>
        ) : showList ? (
          <ChatList desk={desk} onOpened={() => setShowList(false)} />
        ) : (
          <>
            {conversation}
            {desk.steps.length ? steps : null}
          </>
        )}
      </ScrollView>
      <View style={{ borderTopWidth: 1, borderTopColor: t.line, backgroundColor: t.bg, paddingHorizontal: wide ? 32 : 12, paddingVertical: 10 }}>
        <View style={{ maxWidth: 1176, width: "100%", alignSelf: "center" }}>{composer}</View>
      </View>
    </View>
  );
}
