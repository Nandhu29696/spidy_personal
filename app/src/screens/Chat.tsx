// P1 Command Center: a conversation with SPIDY across all Phase 2 agents.
// Each run's steps stream in live (Server-Sent Events on web, polling on
// native), and anything that needs a confirm appears right here. Chats are
// stored (ADR 0034): the list sits beside the thread when wide, behind the
// menu button when compact. The steps open by themselves while SPIDY works, and stay.
import * as Clipboard from "expo-clipboard";
import React, { useEffect, useRef, useState } from "react";
import { Image, Linking, Platform, Pressable, ScrollView, TextInput, View } from "react-native";

import { useI18n } from "../i18n";
import { agentColor, ApprovalSheet, Button, CommandBar, hoverTitle, Icon, IconButton, IconName, Logo, Reply, Skeleton, styles, T, Tag, TraceTimeline, useTheme, WorkflowGraph } from "../ui";
import { plainReply } from "../lib/reply";
import { approvalState, AttachError, canAttachDocuments, pick, splitFiles, tripDates, useOnline, useSession, withTrip, type Attachment, type ApprovalState, type PendingAction, type Picture, type ReplyApproval,
  type Source } from "../lib";
import { canListen, listenOnce, speak, speakReply, stopSpeaking } from "../home/voice";
import { Bell, ConfirmInline, ErrorLine, useToast, useWide } from "./kit";
import { Desk } from "./Shell";
import { AiTag } from "./Trust";
import { useLiveVoice } from "./LiveVoice";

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
    <View style={{ gap: 8 }}>
      <Pressable disabled={running} accessibilityRole="button" accessibilityLabel={tr("chat.newChat")} aria-disabled={running}
        onPress={() => { desk.newThread(); onOpened?.(); }}
        style={({ pressed }) => [styles.row, { gap: 8, minHeight: 44, borderRadius: 999, justifyContent: "center", backgroundColor: t.accentTint,
          opacity: running ? 0.45 : pressed ? 0.8 : 1 }]}>
        <Icon name="add" size={20} color={t.accent} />
        <T w={700} size={15} color={t.accent}>{tr("chat.newChat")}</T>
      </Pressable>
      <T w={700} size={12} muted label style={{ paddingHorizontal: 12, paddingTop: 12, paddingBottom: 2 }} accessibilityRole="header">{tr("chat.chats")}</T>
      <ErrorLine text={error ?? (desk.chatsFailed ? tr("chat.listFailed") : null)} />
      {list === null ? <Skeleton shape="rows" count={3} />
        : !list.length ? <T size={13} muted style={{ paddingHorizontal: 12, paddingTop: 4 }}>{tr("chat.noChats")}</T>
        : list.map((c) => {
          const selected = desk.thread === c.id;
          return (
            <View key={c.id} style={{ gap: 8 }}>
              <View style={[styles.row, { gap: 0, borderRadius: t.radiusInner, backgroundColor: selected ? t.panel2 : "transparent" }]}>
                <Pressable onPress={() => open(c.id)} disabled={running} accessibilityRole="button"
                  accessibilityLabel={tr("chat.open", { title: c.title })} {...({ "aria-current": selected ? "true" : undefined } as object)}
                  style={({ pressed }) => ({ flex: 1, minWidth: 0, paddingVertical: 8, paddingStart: 12, gap: 2, opacity: pressed ? 0.8 : 1 })}>
                  <View style={[styles.row, { gap: 4 }]}>
                    {c.channel === "voice" ? <Icon name="mic" size={15} color={t.muted} /> : null}
                    <T w={selected ? 800 : 600} size={14} numberOfLines={1} style={{ flex: 1 }}>{c.title}</T>
                  </View>
                  <T size={12} muted numberOfLines={1}>{[
                    c.channel === "voice" ? tr("chat.liveCall") : null,
                    c.channel === "voice" && c.call_seconds ? callLength(c.call_seconds, tr) : null,
                    tn("chat.messages", c.messages), tr("chat.lastAt", { date: date(c.last_message_at, false) }),
                  ].filter(Boolean).join(" · ")}</T>
                </Pressable>
                <MessageAction icon="delete-outline" label={tr("chat.delete", { title: c.title })}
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
        const c = m.agent === "you" ? t.muted : agentColor(t, m.agent);
        return (
          <View key={m.agent} style={[styles.row, { gap: 12, alignItems: "flex-start" }]}>
            <View style={{ alignItems: "center" }}>
              <View style={{ width: 30, height: 30, borderRadius: 15, alignItems: "center", justifyContent: "center",
                backgroundColor: t.panel2, borderWidth: 1, borderColor: c }}>
                <Icon name={m.icon} size={16} color={c} />
              </View>
              {k < TEAM.length - 1 ? <View style={{ width: 1, height: 14, backgroundColor: t.line, marginTop: 2 }} /> : null}
            </View>
            <View style={{ flex: 1, gap: 0, paddingTop: 2 }}>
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
    <Pressable ref={hoverTitle(label)} onPress={onPress} accessibilityRole="button" accessibilityLabel={label} hitSlop={6}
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

/** One message: SPIDY's on the left with its logo, the person's on the right.
 * Edit turns the person's message into a box in its place; Send asks it again
 * and SPIDY's answers after it are replaced, as in other chat apps. */
function Bubble({ m, actions, onReview, onSend, reading, onRead }: {
  m: { role: string; text: string; failed?: boolean; sources?: Source[]; pictures?: Picture[]; approvals?: ReplyApproval[] };
  /** The latest approvals, for each one's state now. */
  actions: PendingAction[]; onReview: () => void;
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
  const approvals = (m.approvals ?? []).map((a) => ({ ...a, state: approvalState(a, actions) }));
  const waiting = approvals.some((a) => a.state === "waiting");
  const [editing, setEditing] = useState(false);
  const asked = mine ? splitFiles(m.text) : { text: m.text, files: [] };
  const [value, setValue] = useState(asked.text);
  const [busy, setBusy] = useState(false);
  const words = mine ? m.text : plainReply(m.text);
  const copy = async () => {
    try {
      await Clipboard.setStringAsync(words);
    } catch {
      // Some browsers refuse the clipboard API; a hidden text area still copies.
      if (typeof document === "undefined") return toast({ text: tr("chat.copyFailed"), failed: true });
      const area = Object.assign(document.createElement("textarea"), { value: words });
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
      <View style={{ alignSelf: "stretch", marginStart: "12%", gap: 8, backgroundColor: t.panel2, borderColor: t.accent, borderWidth: 1,
        borderRadius: t.radiusInner, padding: 12 }}>
        <TextInput value={value} onChangeText={setValue} multiline autoFocus accessibilityLabel={tr("chat.editLabel")}
          editable={!busy}
          style={{ color: t.text, fontSize: 15, lineHeight: 22, minHeight: 66, textAlign: rtl ? "right" : "left", outlineStyle: "none" } as any} />
        <View style={[styles.row, { gap: 8, justifyContent: "flex-end" }]}>
          <Button small kind="ghost" label={tr("chat.cancel")} disabled={busy} onPress={() => { setValue(asked.text); setEditing(false); }} />
          <Button small label={tr("chat.send")} icon="send" busy={busy} disabled={!value.trim() || value.trim() === asked.text}
            onPress={() => void send()} />
        </View>
      </View>
    );
  }
  return (
    <View style={{ gap: 2, alignItems: mine ? "flex-end" : "flex-start" }}>
      {/* The row spans the chat column, so a bubble's 80% is of the column, not of its own text. */}
      <View style={[styles.row, { alignSelf: "stretch", gap: 12, alignItems: "flex-start",
        justifyContent: mine ? "flex-end" : "flex-start" }]}>
        {!mine ? <Logo size={40} /> : null}
        <View style={{
          maxWidth: "80%", flexShrink: 1, borderRadius: t.radiusInner, paddingVertical: 12, paddingHorizontal: 16, gap: 8,
          backgroundColor: mine ? t.hero : m.failed ? t.expiredTint : t.panel2,
          borderWidth: mine ? 0 : 1, borderColor: m.failed ? t.expired : t.line,
          borderBottomEndRadius: mine ? 6 : 18, borderTopStartRadius: mine ? 18 : 6,
        }}>
          {mine ? <T size={15} style={{ lineHeight: 23 }}>{asked.text}</T> : m.text ? <Reply text={m.text} /> : null}
          {asked.files.map((name, k) => (
            <View key={k} style={[styles.row, { gap: 8 }]}>
              <Icon name="attach-file" size={14} color={t.heroMuted} />
              <T size={13} color={t.heroMuted} numberOfLines={1} style={{ flexShrink: 1 }}>{name}</T>
            </View>
          ))}
          {m.pictures?.map((p, k) => <Drawn key={k} picture={p} />)}
          {!mine && m.sources?.length ? <Sources sources={m.sources} /> : null}
          {approvals.map((a) => <Asked key={a.id} approval={a} state={a.state} first={!m.text} />)}
          {waiting ? (
            <Pressable onPress={onReview} accessibilityRole="button" style={{ alignSelf: "flex-start" }}>
              <Tag label={tr("chat.reviewApproval")} color={t.text} tint={t.raised} icon="touch-app" />
            </Pressable>
          ) : null}
        </View>
      </View>
      <View style={[styles.row, { gap: 2, paddingStart: mine ? 0 : 50 }]}>
        <MessageAction icon="content-copy" label={tr("chat.copy")} onPress={() => void copy()} />
        {onRead ? <MessageAction icon={reading ? "stop" : "volume-up"} label={reading ? tr("chat.stopReading") : tr("chat.readAloud")}
          onPress={onRead} /> : null}
        {mine && onSend ? <MessageAction icon="edit" label={tr("chat.edit")} onPress={() => { setValue(asked.text); setEditing(true); }} /> : null}
        {!mine ? <AiTag small /> : null}
      </View>
    </View>
  );
}

const STATE_ICON = { waiting: "hourglass-empty", approved: "check-circle", declined: "block", expired: "timer-off", failed: "error-outline" } as const;

/** An approval this reply asked for, with its state now. The question goes once it is answered. */
function Asked({ approval, state, first }: { approval: ReplyApproval; state: ApprovalState; first?: boolean }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const summary = state === "waiting" ? approval.spoken_summary
    : approval.spoken_summary.replace(/([.!؟?])\s+[^.!?؟]*[?؟]$/, "$1");
  return (
    <View testID={`approval-${state}`} style={{ gap: 4, ...(first ? {} : { paddingTop: 8, borderTopWidth: 1, borderTopColor: t.line }) }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name={STATE_ICON[state]} size={15} color={state === "approved" ? t.ok : t.muted} />
        <T size={13} w={700}>{tr(`chat.approvalState.${state}`)}</T>
      </View>
      <T size={14} muted={state !== "waiting"}>{summary}</T>
    </View>
  );
}

/** A picture SPIDY drew. The server keeps no copy, so it can be saved from here. */
function Drawn({ picture }: { picture: Picture }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const uri = `data:${picture.mime_type};base64,${picture.base64}`;
  const save = () => {
    const a = Object.assign(document.createElement("a"), { href: uri, download: `spidy-picture.${picture.mime_type.split("/")[1]}` });
    document.body.appendChild(a);
    a.click();
    a.remove();
  };
  return (
    <View style={{ gap: 8, paddingTop: 4 }}>
      <Image source={{ uri }} accessibilityLabel={tr("chat.picture.alt")} resizeMode="contain"
        style={{ width: 360, maxWidth: "100%", aspectRatio: 1, borderRadius: t.radiusInner, backgroundColor: t.panel }} />
      <T size={12} muted>{tr("chat.picture.note")}</T>
      {Platform.OS === "web" ? <Button small kind="quiet" icon="download" label={tr("chat.picture.save")} onPress={save} /> : null}
    </View>
  );
}

/** The web pages a researched answer came from; each opens in the browser. */
function Sources({ sources }: { sources: Source[] }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View style={{ gap: 4, paddingTop: 8, borderTopWidth: 1, borderTopColor: t.line }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name="public" size={13} color={t.muted} />
        <T size={12} w={700} muted>{tr("chat.sources")}</T>
      </View>
      {sources.map((s, k) => (
        <Pressable key={s.url} onPress={() => void Linking.openURL(s.url)} accessibilityRole="link"
          accessibilityLabel={tr("chat.openSource", { site: s.title })} ref={hoverTitle(s.url)}
          style={({ hovered }: any) => ({ alignSelf: "flex-start", opacity: hovered ? 0.75 : 1 })}>
          <T size={13} style={{ textDecorationLine: "underline" }}>{`${k + 1}. ${s.title}`}</T>
        </Pressable>
      ))}
      <T size={11} muted>{tr("chat.sourcesNote")}</T>
    </View>
  );
}

export function ChatScreen({ desk, deviceNote }: { desk: Desk; deviceNote?: string }) {
  const t = useTheme();
  const { client, signOut } = useSession();
  const i18n = useI18n();
  const { t: tr } = i18n;
  const { wide, width } = useWide();
  /** Room for the steps beside the chat; otherwise they open under the messages. */
  const beside = width >= 1180;
  const [listening, setListening] = useState(false);
  const [showGraph, setShowGraph] = useState(false);
  const [showList, setShowList] = useState(false);
  const [showSteps, setShowSteps] = useState(false);
  /** Files for the next questions of this chat; they stay until removed, so a follow-up can use them. */
  const [files, setFiles] = useState<Attachment[]>([]);
  const sent = useRef(new Map<string, Attachment[]>());  // this chat's sent files by name, for an edited question
  const chatNo = useRef(0);
  const [showAttach, setShowAttach] = useState(false);
  const [pictures, setPictures] = useState(false);
  const [draft, setDraft] = useState<{ text: string } | null>(null);
  useEffect(() => {
    client.chatOptions().then((o) => setPictures(o.pictures)).catch(() => {});
  }, [client]);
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
    if (!m.id) return speak(plainReply(m.text), done);  // not stored on the server: the device voice
    const voice = await speakReply(client, m.id, plainReply(m.text), 1.0, done);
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
    const ids = desk.messages.flatMap((m) => (m.runId ? m.approvals ?? [] : []).map((a) => a.id)).reverse();
    const next = desk.pending.find((p) => ids.includes(p.id) && !dismissed.includes(p.id));
    if (next) setSheet(next);
  }, [desk.pending, desk.messages, dismissed, sheet]);
  const waitingCount = desk.pending.filter((p) => p.id !== sheet?.id).length;

  useEffect(() => {
    startChat().catch(() => {});
  }, [startChat]);

  // The steps open by themselves while SPIDY works, and stay after the answer: they show how it was worked out.
  // Under the messages (no room beside them) the chat then scrolls back to the question and its answer.
  const latest = useRef<React.ComponentRef<typeof View>>(null);
  const latestY = useRef(0);
  const last = desk.messages.length - 1;
  const latestAt = last > 0 && desk.messages[last].role !== "user" && desk.messages[last - 1].role === "user" ? last - 1 : last;
  useEffect(() => {
    if (running) setShowSteps(true);
  }, [running]);
  useEffect(() => {
    if (running || beside || !showSteps || !desk.steps.length || last < 0) {
      scroller.current?.scrollToEnd({ animated: true });
      return undefined;
    }
    const timer = setTimeout(() => {
      const node = latest.current as any;
      if (Platform.OS === "web" && typeof node?.scrollIntoView === "function") node.scrollIntoView({ behavior: "smooth", block: "start" });
      else scroller.current?.scrollTo({ y: latestY.current, animated: true });
    }, 150);
    return () => clearTimeout(timer);
  }, [desk.messages.length, desk.steps.length, showSteps, running]); // eslint-disable-line react-hooks/exhaustive-deps

  const mic = canListen()
    ? () => {
        setListening(true);
        listenOnce((text) => ask(text), () => setListening(false), i18n.lang);
      }
    : undefined;

  const current = desk.conversations?.find((c) => c.id === desk.thread);
  const trip = tripDates(desk.overview?.today ?? desk.briefing?.today);
  const suggestions = withTrip(i18n.list("chat.suggestions"), i18n.t("ask.trip", { from: i18n.date(trip.from, false), to: i18n.date(trip.to, false) }));
  const ideas = suggestions.slice(0, 5);
  const live = useLiveVoice(desk);
  const ask = (text: string) => {
    setShowList(false);
    setShowAttach(false);
    void send(files, () => desk.run(text, files));
  };
  /** The files go with one question, so the box is empty again at once. If no answer came, they return to it. */
  const send = async (going: Attachment[], run: () => Promise<unknown>) => {
    const chat = chatNo.current;
    let answered: unknown = false;
    setFiles([]);
    if (going.length) sent.current.set(going.map((f) => f.name).join("\n"), going);
    try {
      answered = await run();
    } finally {
      if (answered === false && going.length && chatNo.current === chat) setFiles((now) => (now.length ? now : going));
    }
  };
  /** An edited question keeps the files it was first sent with, unless new ones are in the box. */
  const resend = async (k: number, was: string, text: string) => {
    const going = files.length ? files : sent.current.get(splitFiles(was).files.join("\n")) ?? [];
    await send(going, () => desk.editAndRun(k, text, going));
  };
  /** Another chat: the files belonged to the old one. */
  const opened = () => {
    setShowList(false);
    if (!beside) setShowSteps(false);
    setFiles([]);
    sent.current.clear();
    chatNo.current += 1;
  };
  const attach = async (kind: "photo" | "document") => {
    try {
      const more = await pick(kind, files.length);
      if (!more.length) return;
      setFiles((f) => [...f, ...more]);
      setShowAttach(false);
    } catch (e) {
      toast({ text: tr(`chat.attach.${e instanceof AttachError ? e.problem : "unreadable"}`, { name: e instanceof AttachError ? e.file : "" }), failed: true });
    }
  };
  const conversation = (
    <View style={{ gap: 16 }}>
        {desk.threadLoading && !desk.messages.length ? <Skeleton shape="bubbles" count={4} /> : !desk.messages.length ? (
          <View style={{ gap: 16, paddingVertical: wide ? 12 : 0 }}>
            <View style={{ alignItems: "center", gap: 8, paddingVertical: 12 }}>
              <Logo size={92} />
              <T w={800} size={wide ? 28 : 25} style={{ textAlign: "center" }}>{tr("chat.helloTitle")}</T>
              <T size={14} muted style={{ textAlign: "center", maxWidth: 460 }}>{tr("chat.hello")}</T>
            </View>
            {/* A call or its question needs the room: the ideas come back when it ends. */}
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
              {(live.panel ? [] : ideas).map((idea) => (
                <Pressable key={idea} onPress={() => ask(idea)} disabled={running || !online} accessibilityRole="button"
                  style={({ pressed, hovered }: any) => ({ flexGrow: 1, flexBasis: wide ? "45%" : "100%", ...t.inner, borderRadius: t.radiusInner,
                    borderWidth: 1, borderColor: hovered ? t.accent : t.line, backgroundColor: t.panel2, padding: 12,
                    opacity: pressed ? 0.8 : 1, flexDirection: "row", alignItems: "center", gap: 8 })}>
                  <Icon name="north-east" size={16} color={t.muted} />
                  <T size={14} style={{ flex: 1 }}>{idea}</T>
                </Pressable>
              ))}
            </View>
          </View>
        ) : null}
        {desk.messages.map((m, k) => (
          <View key={k} ref={k === latestAt ? latest : undefined}
            onLayout={k === latestAt ? (e) => { latestY.current = e.nativeEvent.layout.y; } : undefined}>
          <Bubble m={m} actions={desk.actions ?? desk.pending}
            onReview={() => review(desk.pending.find((p) => m.approvals?.some((a) => a.id === p.id))?.id)}
            onSend={running || !online ? undefined : (text) => resend(k, m.text, text)}
            reading={reading === k} onRead={m.role === "user" || m.failed ? undefined : () => void readAloud(k, m)} />
          </View>
        ))}
        {running ? (
          <View style={[styles.row, { gap: 8 }]}>
            <Logo size={40} />
            <View style={{ borderRadius: t.radiusInner, borderTopStartRadius: 6, paddingVertical: 8, paddingHorizontal: 16, flexShrink: 1,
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
  );

  const steps = (
    <View testID="chat-steps" style={beside ? { padding: 16, gap: 8 }
      : { backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, padding: 16, gap: 8, ...t.card }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name="timeline" size={19} color={t.muted} />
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

  const stepsLabel = tr(showSteps ? "chat.hideSteps" : "chat.showSteps");
  const languageButton = <View><Button small kind="ghost" label={tr("lang.other")} onPress={i18n.toggle} /></View>;
  const signOutButton = <IconButton icon="logout" label={tr("home.signOut")} onPress={() => void signOut()} />;
  const header = (
    <View style={[styles.row, { gap: 8, minHeight: 64, paddingHorizontal: wide ? 24 : 12, borderBottomWidth: 1, borderBottomColor: t.line }]}>
      {wide ? null : (
        <IconButton icon={showList ? "close" : "menu"} label={tr(showList ? "chat.closeMenu" : "chat.menu")} active={showList}
          onPress={() => setShowList(!showList)} />
      )}
      <T w={800} size={17} numberOfLines={1} style={{ flex: 1, minWidth: 0 }} accessibilityRole="header">{current?.title ?? tr("chat.newChat")}</T>
      {wide ? (
        <Pressable onPress={() => setShowSteps(!showSteps)} accessibilityRole="button" accessibilityLabel={stepsLabel} aria-expanded={showSteps}
          style={({ pressed }) => [styles.row, { gap: 8, minHeight: 44, paddingHorizontal: 16, borderRadius: 999, borderWidth: 1,
            borderColor: showSteps ? t.accent : t.lineStrong, opacity: pressed ? 0.8 : 1 }]}>
          <Icon name="timeline" size={18} color={showSteps ? t.accent : t.text} />
          <T w={700} size={13} color={showSteps ? t.accent : undefined}>{stepsLabel}</T>
        </Pressable>
      ) : <IconButton icon="timeline" label={stepsLabel} active={showSteps} onPress={() => { setShowList(false); setShowSteps(!showSteps); }} />}
      <Bell />
      {wide ? languageButton : null}
      {wide ? signOutButton : null}
    </View>
  );

  const thread = (
    <View style={{ flex: 1, minWidth: 0 }}>
      <ScrollView ref={scroller} style={{ flex: 1 }} showsVerticalScrollIndicator={false}
        contentContainerStyle={{ flexGrow: 1, justifyContent: desk.messages.length || desk.threadLoading ? "flex-start" : "center",
          padding: wide ? 24 : 16, gap: 16, maxWidth: 860 + (wide ? 48 : 28), width: "100%", alignSelf: "center" }}>
        {waitingCount && !sheet ? (
          <View style={[styles.row, { gap: 12, backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusInner,
            paddingVertical: 8, paddingHorizontal: 16 }]}>
            <Icon name="touch-app" size={20} color={t.muted} />
            <T w={700} size={14} style={{ flex: 1 }}>{i18n.tn("chat.waitingBar", waitingCount)}</T>
            <Button small label={tr("chat.review")} icon="visibility" onPress={() => review()} />
          </View>
        ) : null}
        {!wide && showList ? (
          <View style={{ flexGrow: 1, gap: 16 }}>
            <ChatList desk={desk} onOpened={opened} />
            <View style={{ flexGrow: 1 }} />
            <View style={[styles.row, { gap: 12, justifyContent: "space-between", borderTopWidth: 1, borderTopColor: t.line, paddingTop: 16 }]}>
              {languageButton}
              {signOutButton}
            </View>
          </View>
        ) : (
          <>
            {conversation}
            {showSteps && !beside ? steps : null}
          </>
        )}
      </ScrollView>
      <View style={{ paddingHorizontal: wide ? 24 : 12, paddingTop: 8, paddingBottom: 8 }}>
        <View testID="chat-box" style={{ maxWidth: 860, width: "100%", alignSelf: "center", gap: 8 }}>
          {live.panel}
          {showAttach ? (
            <View testID="attach-menu" style={{ gap: 8, padding: 12, borderRadius: t.radiusInner, borderWidth: 1, borderColor: t.line, backgroundColor: t.panel, ...t.card }}>
              <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
                <Button small kind="ghost" icon="photo" label={tr("chat.attach.photo")} onPress={() => void attach("photo")} />
                {canAttachDocuments ? <Button small kind="ghost" icon="description" label={tr("chat.attach.document")} onPress={() => void attach("document")} /> : null}
                {pictures ? <Button small kind="ghost" icon="brush" label={tr("chat.picture.create")}
                  onPress={() => { setShowAttach(false); setDraft({ text: tr("chat.picture.draft") }); }} /> : null}
              </View>
              <T size={12} muted>{tr("chat.attach.note")}</T>
            </View>
          ) : null}
          {files.length ? (
            <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
              {files.map((f, k) => (
                <View key={k} style={[styles.row, { gap: 8, maxWidth: 260, paddingStart: 8, borderRadius: 999, borderWidth: 1, borderColor: t.line, backgroundColor: t.panel2 }]}>
                  {f.uri ? <Image source={{ uri: f.uri }} style={{ width: 28, height: 28, borderRadius: 6 }} /> : <Icon name="description" size={20} color={t.muted} />}
                  <T size={13} numberOfLines={1} style={{ flexShrink: 1 }}>{f.name}</T>
                  <Pressable onPress={() => setFiles(files.filter((_, i) => i !== k))} accessibilityRole="button"
                    accessibilityLabel={tr("chat.attach.remove", { name: f.name })} style={{ width: 40, height: 44, alignItems: "center", justifyContent: "center" }}>
                    <Icon name="close" size={16} color={t.muted} />
                  </Pressable>
                </View>
              ))}
            </View>
          ) : null}
          <CommandBar onSubmit={ask} busy={running} onMic={mic} listening={listening} draft={draft}
            emptyText={files.length ? tr("chat.attach.ask") : undefined}
            leading={online ? (
              <Pressable ref={hoverTitle(tr("chat.attach.open"))} onPress={() => setShowAttach(!showAttach)} disabled={running} accessibilityRole="button"
                accessibilityLabel={tr("chat.attach.open")} aria-expanded={showAttach}
                style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: showAttach ? t.accentTint : "transparent" }}>
                <Icon name="add" size={24} color={showAttach ? t.accent : t.text} />
              </Pressable>
            ) : undefined}
            talk={live.talk ? { label: tr("live.talk"), onPress: live.talk } : undefined}
            send={{ label: tr("chat.send"), compact: !wide }}
            placeholder={tr(wide ? "chat.askAnything" : "chat.askShort")} disabledNote={online ? undefined : tr("chat.needsConnection")} />
          <T testID="ai-agent-note" size={wide ? 12 : 11} muted style={{ textAlign: "center" }}>{tr("chat.note")}</T>
        </View>
      </View>
    </View>
  );

  return (
    // `dir` makes the web build mirror start and end spacing in Arabic.
    <View {...({ dir: i18n.rtl ? "rtl" : "ltr" } as object)} style={{ flex: 1, flexDirection: "row" }}>
      {wide ? (
        <ScrollView showsVerticalScrollIndicator={false} style={{ width: 250, flexGrow: 0, flexShrink: 0, borderEndWidth: 1, borderEndColor: t.line }} contentContainerStyle={{ padding: 16, paddingTop: 16 }}>
          <ChatList desk={desk} onOpened={opened} />
        </ScrollView>
      ) : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        {header}
        <View style={{ flex: 1, flexDirection: "row" }}>
          {thread}
          {showSteps && beside ? (
            <ScrollView showsVerticalScrollIndicator={false} style={{ width: 310, flexGrow: 0, flexShrink: 0, borderStartWidth: 1, borderStartColor: t.line, backgroundColor: t.panel }}>
              {steps}
            </ScrollView>
          ) : null}
        </View>
      </View>
      {sheet ? (
        <ApprovalSheet action={sheet} wide={wide} deviceNote={deviceNote} error={desk.errorFor(sheet.id)} onClose={closeSheet}
          decide={(approve, onStep) => desk.decide(sheet, approve, onStep)} />
      ) : null}
    </View>
  );
}
