// Personal voice, V1 and V2 (ADR 0025, ADR 0041, ADR 0042; docs/voice/). The
// owner reads the consent statement, types their name, records the spoken line
// and gives consent; then they can keep up to two voices and record takes of
// the script lines for each. Every take is checked on the server at once and
// counted on the progress meter. Deleting a voice that keeps takes is an L3
// approval (it appears with the other approvals in More). Training and speaking
// come in V3 to V5. The server keeps the feature off unless it is turned on,
// and only synthetic voices may be used until the data gate (D-V2): the card
// says both. Below it, SpeakerVoices trains another consenting person's voice on
// the team's voice server (ADR 0052), where the server turns that on.
import React, { useEffect, useRef, useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { canRecord, startRecording, type Clip, type Recording, type SpidyClient, SpidyError } from "../lib";
import { Button, Card, Icon, styles, T, Tag, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, Row, useLoad, useToast } from "./kit";
import type { Desk } from "./Shell";
import { SpeakerVoices } from "./SpeakerVoices";

type Consent = {
  enabled: boolean;
  synthetic_only: boolean;
  statement: { version: string; text: string; spoken_line: string };
  voice_clone?: { granted: boolean; at: string | null };
  provider?: { name: string; is_mock: boolean };
};
type Progress = {
  accepted_seconds: number; target_seconds: number; categories_covered: number; categories_needed: number;
  categories_total: number; accepted_takes: number; covered: string[];
};
type Profile = { id: string; name: string; state: string; languages: string[]; progress: Progress };
type Line = { id: string; category: string; text: string };
type Take = {
  id: string; status: string; script_line_id: string | null; category: string | null; duration_s: number; kept: boolean;
  quality: { verdict: string; reasons: string[] } | null;
};

const V = "/me/voice";
const OPEN = ["draft", "collecting", "ready_to_train"];

export function PersonalVoice({ client, desk }: { client: SpidyClient; desk: Desk }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const consent = useLoad(() => client.get<Consent>(`${V}/consent`), [client]);
  const c = consent.data;
  const granted = !!c?.voice_clone?.granted;
  return (
    <Card title={tr("voice.title")} icon="record-voice-over"
      right={c ? <Tag label={!c.enabled ? tr("privacy.off") : granted ? tr("voice.consented") : tr("voice.noConsent")}
        color={!c.enabled ? t.muted : granted ? t.ok : t.text} /> : undefined}>
      {!c ? <ErrorLine text={consent.error} /> : !c.enabled ? (
        <T size={14} muted>{tr("voice.off")}</T>
      ) : (
        <View style={{ gap: 12 }}>
          <View style={[styles.row, { alignItems: "flex-start" }]}>
            <Icon name="warning-amber" size={18} color={t.muted} />
            <T size={13} style={{ flex: 1 }}>{tr("voice.syntheticOnly")}</T>
          </View>
          {c.provider?.is_mock ? <T size={12} muted>{tr("voice.mockProvider")}</T> : null}
          {granted
            ? <Profiles client={client} desk={desk} at={c.voice_clone?.at ?? null} onWithdrawn={consent.reload} />
            : <GiveConsent client={client} statement={c.statement} onGiven={consent.reload} />}
          <SpeakerVoices client={client} />
        </View>
      )}
    </Card>
  );
}

function problemText(e: any, tr: (k: string, v?: Record<string, string>) => string): string {
  if (e instanceof SpidyError && e.code) {
    if (e.code === "recording_unusable") {
      const reasons = ((e.problem?.quality as any)?.reasons ?? []) as string[];
      return tr("voice.err.recording_unusable", { reasons: reasons.map((r) => tr(`voice.reason.${r}`)).join(", ") });
    }
    const known = ["consent_name_mismatch", "consent_name_unknown", "consent_version_stale", "voice_profile_limit",
      "unsupported_audio", "recording_too_large", "recording_duplicate", "voice_profile_locked", "script_line_unknown"];
    if (known.includes(e.code)) return tr(`voice.err.${e.code}`);
  }
  return e?.message ?? tr("plan.failed");
}

/** The browser microphone: Record, a level bar while it runs, Stop gives the WAV clip. */
export function useRecorder(onError: () => void) {
  const [recording, setRecording] = useState<Recording | null>(null);
  const [level, setLevel] = useState(0);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => {
    if (timer.current) clearInterval(timer.current);
    recording?.cancel();
  }, [recording]);

  const start = async () => {
    try {
      const r = await startRecording();
      setRecording(r);
      timer.current = setInterval(() => setLevel(r.level()), 100);
    } catch {
      onError();
    }
  };
  const stop = async (): Promise<Clip | null> => {
    if (!recording) return null;
    if (timer.current) clearInterval(timer.current);
    try {
      return await recording.stop();
    } catch {
      onError();
      return null;
    } finally {
      setRecording(null);
      setLevel(0);
    }
  };
  return { recording, level, start, stop };
}

export function LevelBar({ level }: { level: number }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  return (
    <View accessibilityLabel={tr("voice.level")} style={{ width: 120, height: 8, borderRadius: 4, backgroundColor: t.panel2 }}>
      <View style={{ width: `${Math.round(level * 100)}%`, height: 8, borderRadius: 4, backgroundColor: t.accent }} />
    </View>
  );
}

function GiveConsent({ client, statement, onGiven }: {
  client: SpidyClient; statement: Consent["statement"]; onGiven: () => void;
}) {
  const { t: tr } = useI18n();
  const toast = useToast();
  const [name, setName] = useState("");
  const [clip, setClip] = useState<Clip | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mic = useRecorder(() => setError(tr("voice.err.microphone")));

  const record = async () => {
    setError(null);
    setClip(null);
    await mic.start();
  };
  const stop = async () => setClip(await mic.stop());
  const give = async () => {
    if (!clip) return;
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `${V}/consent`, {
        version: statement.version, purpose: "voice_clone", typed_name: name,
        spoken: { mime_type: "audio/wav", base64: clip.base64 },
      });
      toast({ text: tr("voice.given") });
      onGiven();
    } catch (e: any) {
      setError(problemText(e, tr));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 8 }}>
      <T w={700} size={12} muted label>{tr("voice.statement")}</T>
      <T size={14}>{statement.text}</T>
      <Field label={tr("voice.typedName")} value={name} onChange={setName} placeholder={tr("voice.typedNameHint")} testId="voice-name" />
      <T w={700} size={12} muted label>{tr("voice.readAloud")}</T>
      <T size={15} w={600} style={{ fontStyle: "italic" }}>“{statement.spoken_line}”</T>
      {!canRecord() ? <T size={13} muted>{tr("voice.recordWebOnly")}</T> : (
        <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
          {mic.recording
            ? <Button small kind="ghost" icon="stop" label={tr("voice.stop")} onPress={stop} />
            : <Button small kind="ghost" icon="mic" label={clip ? tr("voice.recordAgain") : tr("voice.record")} onPress={record} />}
          {mic.recording ? <LevelBar level={mic.level} /> : null}
          {clip ? <T size={13} muted>{tr("voice.recorded", { s: clip.seconds.toFixed(1) })}</T> : null}
        </View>
      )}
      <Button small icon="verified-user" label={tr("voice.give")} busy={busy}
        disabled={!clip || !name.trim() || !!mic.recording} onPress={give} />
      <ErrorLine text={error} />
    </View>
  );
}

function progressText(p: Progress, tr: (k: string, v?: Record<string, string>) => string): string {
  return tr("voice.progress", {
    s: String(Math.round(p.accepted_seconds)), target: String(p.target_seconds),
    c: String(p.categories_covered), need: String(p.categories_needed),
  });
}

function Meter({ p }: { p: Progress }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const share = Math.min(1, p.accepted_seconds / p.target_seconds);
  return (
    <View style={{ gap: 4 }}>
      <View accessibilityLabel={progressText(p, tr)} style={{ height: 8, borderRadius: 4, backgroundColor: t.panel2 }}>
        <View style={{ width: `${Math.round(share * 100)}%`, height: 8, borderRadius: 4, backgroundColor: share >= 1 ? t.ok : t.accent }} />
      </View>
      <T size={12} muted>{progressText(p, tr)}</T>
    </View>
  );
}

function Profiles({ client, desk, at, onWithdrawn }: {
  client: SpidyClient; desk: Desk; at: string | null; onWithdrawn: () => void;
}) {
  const t = useTheme();
  const { t: tr, tn } = useI18n();
  const toast = useToast();
  const list = useLoad(() => client.get<Profile[]>(`${V}/profiles`), [client, desk.changes]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [withdrawing, setWithdrawing] = useState(false);

  const act = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      if (done) toast({ text: done });
    } catch (e: any) {
      setError(problemText(e, tr));
    } finally {
      setBusy(false);
    }
  };
  const remove = (p: Profile) => act(async () => {
    const res = await client.send<{ state?: string; tool_id?: string }>("DELETE", `${V}/profiles/${p.id}`);
    setDeleting(null);
    if (res?.tool_id) {  // it keeps takes: an L3 approval, listed with the others in More
      await desk.loadActions();
      toast({ text: tr("voice.approveAbove") });
      return;
    }
    if (open === p.id) setOpen(null);
    await list.reload();
    toast({ text: tr("voice.deleted") });
  });

  return (
    <View style={{ gap: 8 }}>
      <T size={13} muted>{tr("voice.consentedOn", { date: at ? at.slice(0, 10) : "" })}</T>
      <T w={700} size={12} muted label>{tr("voice.profiles")}</T>
      {list.data && list.data.length === 0 ? <Empty icon="graphic-eq" text={tr("voice.noProfiles")} /> : null}
      {(list.data ?? []).map((p, k) => (
        <View key={p.id} style={{ gap: 8 }}>
          <Row first={k === 0} lead={<Icon name="graphic-eq" size={19} color={t.muted} />} title={p.name}
            sub={[tr(`voice.state.${p.state}`), p.languages.join(", ").toUpperCase()].join(" · ")}
            trail={
              <View style={[styles.row, { gap: 8 }]}>
                {OPEN.includes(p.state) ? (
                  <Button small kind="ghost" icon={open === p.id ? "expand-less" : "mic"}
                    label={open === p.id ? tr("voice.closeTakes") : tr("voice.recordTakes")}
                    onPress={() => setOpen(open === p.id ? null : p.id)} disabled={busy} />
                ) : null}
                <Button small kind="ghost" icon="delete-outline" label={tr("voice.delete")}
                  onPress={() => setDeleting(p.id)} disabled={busy} />
              </View>
            } />
          <Meter p={p.progress} />
          {deleting === p.id ? (
            <ConfirmInline busy={busy} onCancel={() => setDeleting(null)} onConfirm={() => remove(p)}
              text={p.progress.accepted_takes
                ? tn("voice.deleteConfirmTakes", p.progress.accepted_takes, { name: p.name })
                : tr("voice.deleteConfirm", { name: p.name })} />
          ) : null}
          {open === p.id ? <Takes client={client} profile={p} onChange={list.reload} /> : null}
        </View>
      ))}
      <View style={[styles.row, { gap: 8, alignItems: "flex-end", flexWrap: "wrap" }]}>
        <Field label={tr("voice.newName")} value={name} onChange={setName} placeholder={tr("voice.newNameHint")} testId="voice-profile-name" />
        <Button small icon="add" label={tr("voice.create")} disabled={!name.trim() || busy} onPress={() => act(async () => {
          await client.send("POST", `${V}/profiles`, { name: name.trim(), languages: ["en"] });
          setName("");
          await list.reload();
        }, tr("voice.created"))} />
      </View>
      <T size={12} muted>{tr("voice.next")}</T>
      {withdrawing ? (
        <ConfirmInline text={tr("voice.withdrawConfirm")} busy={busy} onCancel={() => setWithdrawing(false)}
          onConfirm={() => act(async () => {
            await client.send("DELETE", `${V}/consent/voice_clone`);
            setWithdrawing(false);
            onWithdrawn();
          }, tr("voice.withdrawn"))} />
      ) : (
        <Button small kind="ghost" icon="block" label={tr("voice.withdraw")} onPress={() => setWithdrawing(true)} />
      )}
      <ErrorLine text={error ?? list.error} />
    </View>
  );
}

/** Takes of the script lines for one voice: read the line, record, and the server's verdict at once. */
function Takes({ client, profile, onChange }: { client: SpidyClient; profile: Profile; onChange: () => void }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const script = useLoad(() => client.get<{ lines: Line[] }>(`${V}/script?lang=en`), [client]);
  const takes = useLoad(() => client.get<Take[]>(`${V}/profiles/${profile.id}/recordings`), [client, profile.id]);
  const [index, setIndex] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verdict, setVerdict] = useState<{ ok: boolean; text: string } | null>(null);
  const mic = useRecorder(() => setError(tr("voice.err.microphone")));

  const lines = script.data?.lines ?? [];
  const done = new Set((takes.data ?? []).filter((x) => x.status === "accepted").map((x) => x.script_line_id));
  const firstOpen = Math.max(0, lines.findIndex((l) => !done.has(l.id)));
  const at = index ?? firstOpen;
  const line = lines[at];

  const record = async () => {
    setError(null);
    setVerdict(null);
    await mic.start();
  };
  const stopAndSend = async () => {
    const clip = await mic.stop();
    if (!clip || !line) return;
    setBusy(true);
    try {
      const res = await client.send<{ recording: Take }>("POST", `${V}/profiles/${profile.id}/recordings`, {
        mime_type: "audio/wav", base64: clip.base64, script_line_id: line.id,
      });
      const take = res.recording;
      setVerdict(take.status === "accepted"
        ? { ok: true, text: tr("voice.takeAccepted", { s: take.duration_s.toFixed(1) }) }
        : { ok: false, text: tr("voice.takeRejected", { reasons: (take.quality?.reasons ?? []).map((r) => tr(`voice.reason.${r}`)).join(", ") }) });
      if (take.status === "accepted") setIndex(null);
      await takes.reload();
      onChange();
    } catch (e: any) {
      setError(problemText(e, tr));
    } finally {
      setBusy(false);
    }
  };
  const removeTake = async (id: string) => {
    setError(null);
    try {
      await client.send("DELETE", `${V}/profiles/${profile.id}/recordings/${id}`);
      await takes.reload();
      onChange();
    } catch (e: any) {
      setError(problemText(e, tr));
    }
  };

  return (
    <View style={{ gap: 8, borderColor: t.line, borderWidth: 1, borderRadius: t.radiusInner, padding: 12 }}>
      {profile.state === "ready_to_train" ? <T size={13} color={t.ok}>{tr("voice.readyNote")}</T> : null}
      {line ? (
        <View style={{ gap: 8 }}>
          <T w={700} size={12} muted label>
            {tr("voice.lineOf", { n: String(at + 1), total: String(lines.length), category: tr(`voice.category.${line.category}`) })}
          </T>
          <T size={15} w={600} style={{ fontStyle: "italic" }}>“{line.text}”</T>
          {!canRecord() ? <T size={13} muted>{tr("voice.recordWebOnly")}</T> : (
            <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
              {mic.recording
                ? <Button small kind="ghost" icon="stop" label={tr("voice.stopAndSend")} onPress={stopAndSend} />
                : <Button small kind="ghost" icon="mic" label={tr("voice.recordLine")} onPress={record} busy={busy} />}
              {mic.recording ? <LevelBar level={mic.level} /> : null}
              {!mic.recording ? (
                <Button small kind="ghost" icon="skip-next" label={tr("voice.nextLine")} disabled={busy}
                  onPress={() => { setVerdict(null); setIndex((at + 1) % Math.max(1, lines.length)); }} />
              ) : null}
            </View>
          )}
          {verdict ? (
            <View style={[styles.row, { alignItems: "flex-start" }]}>
              <Icon name={verdict.ok ? "check-circle" : "error-outline"} size={17} color={verdict.ok ? t.ok : t.expired} />
              <T size={13} style={{ flex: 1 }}>{verdict.text}</T>
            </View>
          ) : null}
        </View>
      ) : <ErrorLine text={script.error} />}
      <T w={700} size={12} muted label>{tr("voice.takes")}</T>
      {takes.data && takes.data.length === 0 ? <T size={13} muted>{tr("voice.noTakes")}</T> : null}
      {(takes.data ?? []).map((x, k) => (
        <Row key={x.id} first={k === 0}
          lead={<Icon name={x.status === "accepted" ? "check-circle" : "error-outline"} size={18} color={x.status === "accepted" ? t.ok : t.expired} />}
          title={`${x.category ? tr(`voice.category.${x.category}`) : tr("voice.noLine")} · ${x.duration_s.toFixed(1)} s`}
          sub={x.status === "accepted" ? tr("voice.kept")
            : tr("voice.notKept", { reasons: (x.quality?.reasons ?? []).map((r) => tr(`voice.reason.${r}`)).join(", ") })}
          trail={<Button small kind="ghost" icon="delete-outline" label={tr("voice.deleteTake")} onPress={() => removeTake(x.id)} />} />
      ))}
      <ErrorLine text={error ?? takes.error} />
    </View>
  );
}
