// Live two-way voice (ADR 0056): the "Talk live" button inside the message box, and while a call
// is open, a panel above it with its state, both live transcripts, Stop and End. Web only. Hidden when the
// server has live voice off. The person's own "Live voice" consent is asked for, with what it means,
// before the first call.
import React, { useEffect, useRef, useState } from "react";
import { ScrollView, useWindowDimensions, View } from "react-native";

import { useI18n } from "../i18n";
import { Button, Icon, styles, T, Tag, useTheme } from "../ui";
import { useSession, type LiveStatus } from "../lib";
import { canTalkLive, LiveCall, type LiveEvent, type LiveState } from "../home/live";
import { stopSpeaking } from "../home/voice";
import { useToast } from "./kit";
import { Desk } from "./Shell";

type Line = { who: "you" | "spidy"; text: string; done: boolean };

const KNOWN = new Set(["connect_failed", "ai_consent_off", "voice_consent_off", "busy", "model_unavailable", "quota_exceeded",
  "signed_out", "mic", "live_voice_off"]);

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** `talk` starts a call (absent when live voice is off, or a call or its question is open);
 * `panel` goes above the message box: the consent question, the open call, or what went wrong. */
export function useLiveVoice(desk: Desk): { talk?: () => void; panel: React.ReactNode } {
  const t = useTheme();
  const { t: tr } = useI18n();
  const { client } = useSession();
  const toast = useToast();
  const [status, setStatus] = useState<LiveStatus | null>(null);
  const [asking, setAsking] = useState(false);
  const [state, setState] = useState<LiveState | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const call = useRef<LiveCall | null>(null);
  const able = canTalkLive();
  const { height } = useWindowDimensions();
  const words = useRef<any>(null);
  const problem = (code?: string, message?: string) =>
    code && KNOWN.has(code) ? tr(`live.error.${code}`) : message || tr("live.error.connect_failed");

  useEffect(() => {
    if (able) client.liveStatus().then(setStatus).catch(() => setStatus(null));
  }, [client, able]);
  useEffect(() => () => call.current?.end(), []);
  const inCall = state !== null && state !== "ended";
  useEffect(() => {
    if (!inCall || state === "connecting") return;
    const timer = setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(timer);
  }, [inCall, state]);

  if (!able || !status || status.reason === "live_voice_off") return { panel: null };

  const add = (who: Line["who"], text: string) =>
    setLines((cur) => {
      const last = cur[cur.length - 1];
      if (last && last.who === who && !last.done) return [...cur.slice(0, -1), { ...last, text: last.text + text }];
      return [...cur.filter((l) => l.text.trim()), { who, text, done: false }].slice(-8);
    });

  const onEvent = (e: LiveEvent) => {
    if (e.type === "ready") setLeft(e.max_seconds);
    if (e.type === "heard") add("you", e.text);
    if (e.type === "said") add("spidy", e.text);
    if (e.type === "turn_done") setLines((cur) => cur.map((l) => ({ ...l, done: true })));
    if (e.type === "approval") {
      desk.loadActions().catch(() => {});
      toast({ text: tr("live.approval") });
    }
    if (e.type === "error") setError(problem(e.code, e.message));
    if (e.type === "ended") {
      call.current = null;
      if (e.reason === "time_limit" || e.reason === "quota_exceeded") toast({ text: tr(`live.ended.${e.reason}`) });
      desk.loadConversations().catch(() => {});
      if (e.conversation_id) desk.openThread(e.conversation_id).catch(() => {});
      client.liveStatus().then(setStatus).catch(() => {});
    }
  };

  const start = async () => {
    setError(null);
    setLines([]);
    stopSpeaking();
    const c = new LiveCall(client, { onEvent, onState: setState });
    call.current = c;
    try {
      await c.start();
    } catch (e: any) {
      call.current = null;
      setState(null);
      const mic = e?.name === "NotAllowedError" || e?.name === "NotFoundError";
      setError(problem(mic ? "mic" : e?.code, e?.message));
    }
  };

  const press = () => {
    setError(null);
    if (status.reason === "voice_consent_off") return setAsking(true);
    if (status.reason) return setError(problem(status.reason));
    start();
  };

  const consentAndStart = async () => {
    setError(null);
    try {
      await client.send("PUT", "/me/consents/voice", { granted: true });
      setAsking(false);
      setStatus({ ...status, available: true, reason: null });
      await start();
    } catch (e: any) {
      setError(problem(e?.code, e?.message));
    }
  };

  if (asking) {
    return { panel: (
      <View style={{ gap: 10, padding: 14, borderRadius: t.radiusInner, borderWidth: 1, borderColor: t.muted, backgroundColor: t.panel2, marginBottom: 10 }}>
        <View style={[styles.row, { gap: 8 }]}>
          <Icon name="graphic-eq" size={20} color={t.muted} />
          <T w={700} size={15}>{tr("live.consentTitle")}</T>
        </View>
        <T size={13}>{tr("live.consentBody")}</T>
        <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
          <Button small icon="mic" label={tr("live.consentYes")} onPress={consentAndStart} />
          <Button small kind="quiet" label={tr("live.consentNo")} onPress={() => setAsking(false)} />
        </View>
        {error ? <T size={13} color={t.expired}>{error}</T> : null}
      </View>
    ) };
  }

  if (!inCall) {
    return {
      talk: () => void press(),
      panel: error ? <T size={13} color={t.expired} accessibilityLiveRegion="polite" style={{ marginBottom: 8 }}>{error}</T> : null,
    };
  }

  const label = state === "connecting" ? tr("live.connecting") : state === "speaking" ? tr("live.speaking") : tr("live.listening");
  const color = state === "speaking" ? t.text : state === "listening" ? t.ok : t.muted;
  return { panel: (
    <View accessibilityLiveRegion="polite" style={{ gap: 10, padding: 14, borderRadius: t.radiusInner, borderWidth: 1, borderColor: color, backgroundColor: t.panel, marginBottom: 10 }}>
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        <Icon name="graphic-eq" size={20} color={color} />
        <T w={700} size={15}>{tr("live.title")}</T>
        <Tag label={label} color={color} />
        {state !== "connecting" ? <T size={12} muted>{tr("live.left", { time: clock(left) })}</T> : null}
        <View style={{ flex: 1 }} />
        {state === "speaking" ? <Button small kind="quiet" icon="stop" label={tr("live.stop")} onPress={() => call.current?.interrupt()} /> : null}
        <Button small kind="danger" icon="call-end" label={tr("live.end")} onPress={() => call.current?.end()} />
      </View>
      {lines.length ? (
        // The newest words stay in view; a long call scrolls inside the panel instead of pushing the page.
        <ScrollView ref={words} showsVerticalScrollIndicator={false} style={{ maxHeight: Math.max(120, height * 0.45) }}
          contentContainerStyle={{ gap: 6 }} onContentSizeChange={() => words.current?.scrollToEnd({ animated: false })}>
          {lines.map((l, k) => (
            <T key={k} size={14} muted={l.who === "you"}>
              <T w={700} size={14}>{l.who === "you" ? tr("live.you") : "SPIDY"}: </T>
              {l.text.trim()}
            </T>
          ))}
        </ScrollView>
      ) : (
        <T size={13} muted>{tr("live.hint")}</T>
      )}
      <T size={12} muted>{tr("live.privacy")}</T>
      {error ? <T size={13} color={t.expired}>{error}</T> : null}
    </View>
  ) };
}
