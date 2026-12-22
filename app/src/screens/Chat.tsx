// P1 Command Center: a conversation with SPIDY across all Phase 2 agents.
// Each run's steps stream in live (Server-Sent Events on web, polling on
// native), and anything that needs a confirm appears right here. Chats are
// stored (ADR 0034): the list sits beside the thread when wide, behind a
// "Chats" button when compact.
import * as Clipboard from "expo-clipboard";
import React, { useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, TextInput, View } from "react-native";

import { useI18n } from "../i18n";
import { agentColor, ApprovalSheet, Button, CommandBar, Icon, IconButton, IconName, Orb, Skeleton, styles, T, Tag, TraceTimeline, useTheme, WorkflowGraph } from "../ui";
import { tripDates, useOnline, useSession, withTrip, type PendingAction, type Source } from "../lib";
import { canListen, listenOnce, speak, speakReply, stopSpeaking } from "../home/voice";
import { ConfirmInline, Empty, ErrorLine, TitleRow, TopBar, useToast, useWide } from "./kit";
import { Desk } from "./Shell";
import { AiNote, AiTag } from "./Trust";
import { LiveVoice } from "./LiveVoice";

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
      </View>
      <T size={12} muted>{tr("chat.chatsNote")}</T>
      <Button small kind="quiet" icon="add-comment" label={tr("chat.newChat")} disabled={running} block
        onPress={() => { desk.newThread(); onOpened?.(); }} />
      <ErrorLine text={error ?? (desk.chatsFailed ? tr("chat.listFailed") : null)} />
      {list === null ? <Skeleton shape="rows" count={3} />
        : !list.length ? <Empty icon="chat-bubble-outline" text={tr("chat.noChats")} />
        : list.map((c, k) => {
          const selected = desk.thread === c.id;
          return (
            <View key={c.id} style={{ gap: 8, borderTopWidth: k ? 1 : 0, borderTopColor: t.line, paddingTop: k ? 8 : 0 }}>
              <View style={[styles.row, { gap: 6 }]}>
                <Pressable onPress={() => open(c.id)} disabled={running} accessibilityRole="button"
                  accessibilityLabel={tr("chat.open", { title: c.title })} {...({ "aria-current": selected ? "true" : undefined } as object)}
                  style={({ pressed }) => ({ flex: 1, borderRadius: 12, padding: 8, gap: 2, opacity: pressed ? 0.8 : 1,
                    backgroundColor: selected ? t.accentTint : "transparent" })}>
                  <View style={[styles.row, { gap: 4 }]}>
                    {c.channel === "voice" ? <Icon name="mic" size={15} color={t.accent} /> : null}
                    <T w={selected ? 800 : 600} size={14} numberOfLines={1} style={{ flex: 1 }}>{c.title}</T>
                  </View>
                  <T size={12} muted>{[
                    c.channel === "voice" ? tr("chat.liveCall") : null,
                    c.channel === "voice" && c.call_seconds ? callLength(c.call_seconds, tr) : null,
                    tn("chat.messages", c.messages), tr("chat.lastAt", { date: date(c.last_message_at, false) }),
                  ].filter(Boolean).join(" · ")}</T>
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

/** A live call's length for the chat list: "45 s" or "2 min 15 s". */
function callLength(seconds: number, tr: (key: string, vars?: Record<string, string | number>) => string): string {
  const s = Math.max(1, Math.round(seconds));
  return s < 60 ? tr("chat.callSeconds", { s }) : tr("chat.callMinutes", { m: Math.floor(s / 60), s: s % 60 });
}

/** The agents a request passes through, shown before the first step of a run arrives. */
const TEAM: { agent: string; icon: IconName }[] = [
  { agent: "listener", icon: "hearing" },
  { agent: "guardian", icon: "shield" },
  { agent: "memory", icon: "inventory-2" },
  { agent: "brain", icon: "psychology" },
  { agent: "you", icon: "fingerprint" },
];

function AgentTeam() {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View style={{ gap: 12 }}>
      <T size={13} muted>{tr("chat.team.note")}</T>
      {TEAM.map((m, k) => {
        const c = m.agent === "you" ? t.violet : agentColor(t, m.agent);
        return (
          <View key={m.agent} style={[styles.row, { gap: 12, alignItems: "flex-start" }]}>
            <View style={{ alignItems: "center" }}>
              <View style={{ width: 30, height: 30, borderRadius: 15, alignItems: "center", justifyContent: "center",
                backgroundColor: t.panel2, borderWidth: 1, borderColor: c }}>
                <Icon name={m.icon} size={16} color={c} />
              </View>
              {k < TEAM.length - 1 ? <View style={{ width: 1, height: 14, backgroundColor: t.line, marginTop: 2 }} /> : null}
            </View>
            <View style={{ flex: 1, gap: 1, paddingTop: 2 }}>
              <T w={800} size={13} color={c}>{tr(`chat.team.${m.agent}.name`)}</T>
              <T size={13} muted>{tr(`chat.team.${m.agent}.what`)}</T>
            </View>
          </View>
        );
      })}
    </View>
  );
}

/** An icon button under a message (Copy, Edit); its name is read out and shown on hover. */
function MessageAction({ icon, label, onPress }: { icon: IconName; label: string; onPress: () => void }) {
  const t = useTheme();
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} hitSlop={6}
      {...({ title: label } as any)}
      style={{ minWidth: 40, minHeight: 44, marginVertical: -8, alignItems: "center", justifyContent: "center" }}>
      {({ pressed, hovered }: any) => (
        <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center",
          backgroundColor: hovered ? t.panel2 : "transparent", opacity: pressed ? 0.7 : 1 }}>
          <Icon name={icon} size={15} color={t.muted} />
        </View>
      )}
    </Pressable>
  );
}

/** One message: SPIDY's on the left with its orb, the person's on the right.
 * Edit turns the person's message into a box in its place; Send asks it again
 * and SPIDY's answers after it are replaced, as in other chat apps. */
function Bubble({ m, waiting, onReview, onSend, reading, onRead }: {
  m: { role: string; text: string; failed?: boolean; sources?: Source[] }; waiting: boolean; onReview: () => void;
  /** This reply is being read aloud now. */
  reading?: boolean;
  /** Reads this reply aloud, or stops it; absent for the person's own messages. */
  onRead?: () => void;
  /** Present when this message can be edited now. */
  onSend?: (text: string) => Promise<void>;
}) {
  const t = useTheme();
  const { t: tr, rtl } = useI18n();
  const toast = useToast();
  const mine = m.role === "user";
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(m.text);
  const [busy, setBusy] = useState(false);
  const copy = async () => {
    try {
      await Clipboard.setStringAsync(m.text);
    } catch {
      // Some browsers refuse the clipboard API; a hidden text area still copies.
      if (typeof document === "undefined") return toast({ text: tr("chat.copyFailed"), failed: true });
      const area = Object.assign(document.createElement("textarea"), { value: m.text });
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      if (!ok) return toast({ text: tr("chat.copyFailed"), failed: true });
    }
    toast({ text: tr("chat.copied") });
  };
  const send = async () => {
    if (!onSend || !value.trim()) return;
    setBusy(true);
    try {
      await onSend(value.trim());
      setEditing(false);
    } catch {
      toast({ text: tr("chat.editFailed"), failed: true });
    } finally {
      setBusy(false);
    }
  };

  if (editing) {
    return (
      <View style={{ alignSelf: "stretch", marginStart: "12%", gap: 10, backgroundColor: t.panel2, borderColor: t.accent, borderWidth: 1,
        borderRadius: 18, padding: 12 }}>
        <TextInput value={value} onChangeText={setValue} multiline autoFocus accessibilityLabel={tr("chat.editLabel")}
          editable={!busy}
          style={{ color: t.text, fontSize: 15, lineHeight: 22, minHeight: 66, textAlign: rtl ? "right" : "left", outlineStyle: "none" } as any} />
        <View style={[styles.row, { gap: 8, justifyContent: "flex-end" }]}>
          <Button small kind="ghost" label={tr("chat.cancel")} disabled={busy} onPress={() => { setValue(m.text); setEditing(false); }} />
          <Button small label={tr("chat.send")} icon="send" busy={busy} disabled={!value.trim() || value.trim() === m.text}
            onPress={() => void send()} />
        </View>
      </View>
    );
  }
  return (
    <View style={{ gap: 2, alignItems: mine ? "flex-end" : "flex-start" }}>
      {/* The row spans the chat column, so a bubble's 80% is of the column, not of its own text. */}
      <View style={[styles.row, { alignSelf: "stretch", gap: 10, alignItems: "flex-end",
        justifyContent: mine ? "flex-end" : "flex-start" }]}>
        {!mine ? <View style={{ paddingBottom: 4 }}><Orb size={28} /></View> : null}
        <View style={{
          maxWidth: "80%", flexShrink: 1, borderRadius: 18, paddingVertical: 10, paddingHorizontal: 14, gap: 6,
          backgroundColor: mine ? t.accent : m.failed ? t.expiredTint : t.panel2,
          borderWidth: mine ? 0 : 1, borderColor: m.failed ? t.expired : t.line,
          borderBottomEndRadius: mine ? 6 : 18, borderBottomStartRadius: mine ? 18 : 6,
        }}>
          {!mine ? (
            <View style={[styles.row, { gap: 6 }]}>
              <T w={800} size={11} color={t.accent} label>SPIDY</T>
              <AiTag small />
            </View>
          ) : null}
          <T size={15} color={mine ? t.onAccent : undefined} style={{ lineHeight: 22 }}>{m.text}</T>
          {!mine && m.sources?.length ? <Sources sources={m.sources} /> : null}
          {waiting ? (
            <Pressable onPress={onReview} accessibilityRole="button" style={{ alignSelf: "flex-start" }}>
              <Tag label={tr("chat.reviewApproval")} color={t.violet} tint={t.violetTint} icon="touch-app" />
            </Pressable>
          ) : null}
        </View>
      </View>
      <View style={[styles.row, { gap: 2, paddingStart: mine ? 0 : 38 }]}>
        <MessageAction icon="content-copy" label={tr("chat.copy")} onPress={() => void copy()} />
        {onRead ? <MessageAction icon={reading ? "stop" : "volume-up"} label={reading ? tr("chat.stopReading") : tr("chat.readAloud")}
          onPress={onRead} /> : null}
        {mine && onSend ? <MessageAction icon="edit" label={tr("chat.edit")} onPress={() => { setValue(m.text); setEditing(true); }} /> : null}
      </View>
    </View>
  );
}

/** The web pages a researched answer came from; each opens in the browser. */
function Sources({ sources }: { sources: Source[] }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View style={{ gap: 4, paddingTop: 6, borderTopWidth: 1, borderTopColor: t.line }}>
      <View style={[styles.row, { gap: 6 }]}>
        <Icon name="public" size={13} color={t.muted} />
        <T size={12} w={700} muted>{tr("chat.sources")}</T>
      </View>
      {sources.map((s, k) => (
        <Pressable key={s.url} onPress={() => void Linking.openURL(s.url)} accessibilityRole="link"
          accessibilityLabel={tr("chat.openSource", { site: s.title })} {...({ title: s.url } as any)}
          style={({ hovered }: any) => ({ alignSelf: "flex-start", opacity: hovered ? 0.75 : 1 })}>
          <T size={13} color={t.accent} style={{ textDecorationLine: "underline" }}>{`${k + 1}. ${s.title}`}</T>
        </Pressable>
      ))}
      <T size={11} muted>{tr("chat.sourcesNote")}</T>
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
  /** The reply being read aloud, by its place in the chat. */
  const [reading, setReading] = useState<number | null>(null);
  const toast = useToast();
  const online = useOnline();
  const scroller = useRef<any>(null);
  const running = desk.runState === "running";
  const { startChat } = desk;
  /** The approval open in the pop-up, kept after it is decided so the pop-up can say how it ended. */
  const [sheet, setSheet] = useState<PendingAction | null>(null);
  const [stopping, setStopping] = useState(false);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const closeSheet = () => {
    if (sheet) setDismissed((d) => [...d, sheet.id]);
    setSheet(null);
  };
  /** Reads a reply in the personal voice when this account has one, else SPIDY's natural AI voice when it is on
   * (both labelled AI voice), else the device voice. */
  const readAloud = async (k: number, m: { id?: string | null; text: string }) => {
    if (reading === k) {
      stopSpeaking();
      setReading(null);
      return;
    }
    setReading(k);
    const done = () => setReading((r) => (r === k ? null : r));
    if (!m.id) return speak(m.text, done);  // not stored on the server: the device voice
    const voice = await speakReply(client, m.id, m.text, 1.0, done);
    if (voice === "personal") toast({ text: tr("chat.readInPersonalVoice") });
    else if (voice === "natural") toast({ text: tr("chat.readInNaturalVoice") });
  };
  useEffect(() => () => stopSpeaking(), []);
  useEffect(() => {  // another chat: whatever was being read belongs to the old one
    stopSpeaking();
    setReading(null);
  }, [desk.thread]);
  const review = (id?: string | null) => {
    const a = desk.pending.find((p) => p.id === id) ?? desk.pending[0];
    if (a) setSheet(a);
  };

  // A request in this chat that needs an OK opens it in a pop-up straight away.
  useEffect(() => {
    if (sheet) return;
    const ids = desk.messages.flatMap((m) => m.actionIds ?? (m.actionId ? [m.actionId] : [])).reverse();
    const next = desk.pending.find((p) => ids.includes(p.id) && !dismissed.includes(p.id));
    if (next) setSheet(next);
  }, [desk.pending, desk.messages, dismissed, sheet]);
  const waitingCount = desk.pending.filter((p) => p.id !== sheet?.id).length;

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

  const current = desk.conversations?.find((c) => c.id === desk.thread);
  const trip = tripDates(desk.overview?.today ?? desk.briefing?.today);
  const suggestions = withTrip(i18n.list("chat.suggestions"), i18n.t("ask.trip", { from: i18n.date(trip.from, false), to: i18n.date(trip.to, false) }));
  const ideas = suggestions.slice(0, 5);
  const conversation = (
    <View style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: 20, overflow: "hidden",
      minHeight: wide ? 520 : undefined }}>
      <View style={[styles.row, { gap: 10, paddingHorizontal: 16, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: t.line }]}>
        <Orb size={22} />
        <View style={{ flex: 1 }}>
          <T w={800} size={15} numberOfLines={1}>{current?.title ?? tr("chat.newChat")}</T>
          <T size={12} muted>{tr("chat.threadNote")}</T>
        </View>
      </View>
      <View style={{ padding: 16, gap: 14 }}>
        <AiNote client={client} />
        {desk.threadLoading && !desk.messages.length ? <Skeleton shape="bubbles" count={4} /> : !desk.messages.length ? (
          <View style={{ gap: 14, paddingVertical: wide ? 12 : 0 }}>
            <View style={{ alignItems: "center", gap: 8, paddingVertical: 8 }}>
              <Orb size={44} />
              <T w={800} size={18} style={{ textAlign: "center" }}>{tr("chat.helloTitle")}</T>
              <T size={14} muted style={{ textAlign: "center", maxWidth: 460 }}>{tr("chat.hello")}</T>
            </View>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
              {ideas.map((idea) => (
                <Pressable key={idea} onPress={() => desk.run(idea)} disabled={running || !online} accessibilityRole="button"
                  style={({ pressed, hovered }: any) => ({ flexGrow: 1, flexBasis: wide ? "45%" : "100%", borderRadius: 14,
                    borderWidth: 1, borderColor: hovered ? t.accent : t.line, backgroundColor: t.panel2, padding: 12,
                    opacity: pressed ? 0.8 : 1, flexDirection: "row", alignItems: "center", gap: 10 })}>
                  <Icon name="north-east" size={16} color={t.accent} />
                  <T size={14} style={{ flex: 1 }}>{idea}</T>
                </Pressable>
              ))}
            </View>
          </View>
        ) : null}
        {desk.messages.map((m, k) => (
          <Bubble key={k} m={m} waiting={desk.pending.some((p) => (m.actionIds ?? [m.actionId]).includes(p.id))}
            onReview={() => review(desk.pending.find((p) => (m.actionIds ?? [m.actionId]).includes(p.id))?.id)}
            onSend={running || !online ? undefined : (text) => desk.editAndRun(k, text)}
            reading={reading === k} onRead={m.role === "user" || m.failed ? undefined : () => void readAloud(k, m)} />
        ))}
        {running ? (
          <View style={[styles.row, { gap: 10 }]}>
            <Orb size={28} />
            <View style={{ borderRadius: 18, borderBottomStartRadius: 6, paddingVertical: 10, paddingHorizontal: 14,
              backgroundColor: t.panel2, borderWidth: 1, borderColor: t.line }}>
              <T size={13} muted>{tr("chat.thinking")}</T>
            </View>
            <Button small kind="quiet" label={stopping ? tr("chat.stopping") : tr("chat.stop")} disabled={stopping}
              onPress={() => {
                setStopping(true);
                desk.stopRun().catch(() => toast({ text: tr("chat.stopFailed"), failed: true })).finally(() => setStopping(false));
              }} />
          </View>
        ) : null}
      </View>
    </View>
  );

  const steps = (
    <View style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: 20, padding: 16, gap: 10 }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name="timeline" size={19} color={t.accent} />
        <T w={800} size={15} style={{ flex: 1 }}>{tr("ask.how")}</T>
      </View>
      {desk.transport ? (
        <View style={{ alignSelf: "flex-start" }}>
          <Tag label={desk.transport === "stream" ? tr("chat.streamed") : tr("chat.polled")}
            color={desk.transport === "stream" ? t.ok : t.muted} tint={t.panel2} icon={desk.transport === "stream" ? "bolt" : "sync"} />
        </View>
      ) : null}
      {desk.meta ? <T mono size={11} muted>{desk.meta}</T> : null}
      {desk.steps.length ? (
        <>
          <Button small kind="quiet" icon="hub" label={showGraph ? tr("ask.hideAgents") : tr("ask.showAgents")} onPress={() => setShowGraph(!showGraph)} />
          {showGraph ? <WorkflowGraph steps={desk.steps} finished={!running && desk.runState !== "waiting"} /> : null}
        </>
      ) : null}
      {desk.steps.length ? <TraceTimeline steps={desk.steps} emptyText={tr("chat.noSteps")} /> : <AgentTeam />}
    </View>
  );

  const composer = (
    <CommandBar onSubmit={desk.run} busy={running} suggestions={desk.messages.length ? suggestions : []} onMic={mic} listening={listening}
      placeholder={tr("chat.placeholder")} disabledNote={online ? undefined : tr("chat.needsConnection")} />
  );

  return (
    <View style={{ flex: 1 }}>
      <ScrollView ref={scroller} style={{ flex: 1 }}
        contentContainerStyle={{ padding: wide ? 32 : 16, paddingTop: wide ? 28 : 20, gap: 16, maxWidth: 1240, width: "100%", alignSelf: "center" }}>
        <TopBar />
        <TitleRow title={tr("chat.title")} subtitle={tr("chat.subtitle")} right={!wide ? (
          <IconButton icon={showList ? (i18n.rtl ? "arrow-forward" : "arrow-back") : "forum"} label={showList ? tr("chat.back") : tr("chat.showChats")}
            active={showList} onPress={() => setShowList(!showList)} />
        ) : undefined} />
        {waitingCount && !sheet ? (
          <View style={[styles.row, { gap: 12, backgroundColor: t.violetTint, borderColor: t.violet, borderWidth: 1, borderRadius: 16,
            paddingVertical: 10, paddingHorizontal: 14 }]}>
            <Icon name="touch-app" size={20} color={t.violet} />
            <T w={700} size={14} style={{ flex: 1 }}>{i18n.tn("chat.waitingBar", waitingCount)}</T>
            <Button small label={tr("chat.review")} icon="visibility" onPress={() => review()} />
          </View>
        ) : null}
        {wide ? (
          <View style={{ flexDirection: "row", gap: 20, alignItems: "flex-start" }}>
            <View style={{ width: 260, gap: 16 }}><ChatList desk={desk} /></View>
            <View style={{ flex: 1.6, gap: 16 }}>{conversation}</View>
            <View style={{ flex: 1, gap: 16, minWidth: 280 }}>{steps}</View>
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
        <View style={{ maxWidth: 1176, width: "100%", alignSelf: "center" }}>
          <LiveVoice desk={desk} />
          {composer}
        </View>
      </View>
      {sheet ? (
        <ApprovalSheet action={sheet} wide={wide} deviceNote={deviceNote} error={desk.errorFor(sheet.id)} onClose={closeSheet}
          decide={(approve, onStep) => desk.decide(sheet, approve, onStep)} />
      ) : null}
    </View>
  );
}
